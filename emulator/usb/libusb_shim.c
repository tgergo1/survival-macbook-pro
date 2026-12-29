/* A stand-in for libusb-1.0: the makers' own libraries and tools (libhackrf, librtlsdr, libairspyhf, rtl_433) run unchanged,
 * but the devices they find are the emulated ones. Every socket in $SLED_USB is one plugged-in device (emulator/usb/devices.py).
 *
 *     cc -shared -fPIC -o libusb-1.0.so.0 libusb_shim.c -lpthread        and LD_LIBRARY_PATH in front of the program
 *
 * Only what those libraries use is here. A device that is pulled answers LIBUSB_ERROR_NO_DEVICE, as the real library does. */
#include <dirent.h>
#include <errno.h>
#include <libusb-1.0/libusb.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

struct ask { uint8_t op, type, request, endpoint; uint16_t value, index; uint32_t length; };     /* op: 0 describe, 1 control, 2 in, 3 out */
enum { DESCRIBE, CONTROL, IN, OUT };

struct libusb_device { char path[108]; int refs; uint8_t desc[18]; char text[3][64]; uint8_t address; };
struct node { struct libusb_transfer *t; struct node *next; int cancelled; };
struct libusb_device_handle { struct libusb_device *dev; struct libusb_context *ctx; int ctl, data, configuration; struct node *current; pthread_mutex_t lock, data_lock; };
struct libusb_context { pthread_mutex_t lock; struct node *head; };
static struct libusb_context shared = {.lock = PTHREAD_MUTEX_INITIALIZER};

static int all(int fd, void *p, size_t n, int out) {
    char *c = p;
    while (n) {
        ssize_t k = out ? send(fd, c, n, MSG_NOSIGNAL) : recv(fd, c, n, 0);
        if (k < 0 && errno == EINTR) continue;
        if (k <= 0) return -1;
        c += k, n -= (size_t)k;
    }
    return 0;
}

static int dial(const char *path) {
    struct sockaddr_un a = {.sun_family = AF_UNIX};
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    strncpy(a.sun_path, path, sizeof a.sun_path - 1);
    if (fd >= 0 && connect(fd, (struct sockaddr *)&a, sizeof a) < 0) close(fd), fd = -1;
    return fd;
}

/* one question and its answer; returns bytes moved or a libusb error */
static int talk(int fd, struct ask q, void *data) {
    int32_t n;
    int out = q.op == OUT || (q.op == CONTROL && !(q.type & 0x80));
    if (all(fd, &q, sizeof q, 1) || (out && q.length && all(fd, data, q.length, 1)) || all(fd, &n, 4, 0)) return LIBUSB_ERROR_NO_DEVICE;
    if (!out && n > 0 && all(fd, data, (size_t)n, 0)) return LIBUSB_ERROR_NO_DEVICE;
    return n;
}

int libusb_init(libusb_context **c) { if (c) { *c = calloc(1, sizeof **c); pthread_mutex_init(&(*c)->lock, NULL); } return 0; }
int libusb_init_context(libusb_context **c, const struct libusb_init_option o[], int n) { (void)o, (void)n; return libusb_init(c); }
void libusb_exit(libusb_context *c) { free(c); }
void libusb_set_debug(libusb_context *c, int l) { (void)c, (void)l; }
int libusb_set_option(libusb_context *c, enum libusb_option o, ...) { (void)c, (void)o; return 0; }
int libusb_has_capability(uint32_t c) { return c == LIBUSB_CAP_HAS_CAPABILITY; }
const struct libusb_version *libusb_get_version(void) { static const struct libusb_version v = {1, 0, 27, 0, "", "emulated sled"}; return &v; }

static int name_order(const void *a, const void *b) { return strcmp((*(struct libusb_device *const *)a)->path, (*(struct libusb_device *const *)b)->path); }

ssize_t libusb_get_device_list(libusb_context *c, libusb_device ***list) {
    (void)c;
    const char *dir = getenv("SLED_USB");
    libusb_device **l = calloc(65, sizeof *l);
    ssize_t n = 0;
    DIR *d = dir ? opendir(dir) : NULL;
    for (struct dirent *e; d && n < 64 && (e = readdir(d));) {
        if (!strstr(e->d_name, ".sock")) continue;
        struct libusb_device *v = calloc(1, sizeof *v);
        uint8_t b[18 + 3 * 64];
        snprintf(v->path, sizeof v->path, "%.60s/%.40s", dir, e->d_name);
        int fd = dial(v->path);
        if (fd < 0 || talk(fd, (struct ask){.op = DESCRIBE}, b) != sizeof b) { if (fd >= 0) close(fd); free(v); continue; }
        close(fd);
        memcpy(v->desc, b, 18), memcpy(v->text, b + 18, sizeof v->text);
        v->refs = 1;
        l[n++] = v;
    }
    if (d) closedir(d);
    qsort(l, (size_t)n, sizeof *l, name_order);
    for (ssize_t i = 0; i < n; i++) l[i]->address = (uint8_t)(i + 1);
    *list = l;
    return n;
}

libusb_device *libusb_ref_device(libusb_device *d) { __atomic_add_fetch(&d->refs, 1, __ATOMIC_SEQ_CST); return d; }
void libusb_unref_device(libusb_device *d) { if (!__atomic_sub_fetch(&d->refs, 1, __ATOMIC_SEQ_CST)) free(d); }
void libusb_free_device_list(libusb_device **l, int unref) { for (int i = 0; unref && l[i]; i++) libusb_unref_device(l[i]); free(l); }
uint8_t libusb_get_bus_number(libusb_device *d) { (void)d; return 1; }
uint8_t libusb_get_device_address(libusb_device *d) { return d->address; }
uint8_t libusb_get_port_number(libusb_device *d) { return d->address; }
int libusb_get_port_numbers(libusb_device *d, uint8_t *p, int n) { if (n) p[0] = d->address; return 1; }
int libusb_get_device_speed(libusb_device *d) { (void)d; return LIBUSB_SPEED_HIGH; }

int libusb_get_device_descriptor(libusb_device *d, struct libusb_device_descriptor *o) {
    const uint8_t *b = d->desc;
    *o = (struct libusb_device_descriptor){b[0], b[1], (uint16_t)(b[2] | b[3] << 8), b[4], b[5], b[6], b[7], (uint16_t)(b[8] | b[9] << 8), (uint16_t)(b[10] | b[11] << 8),
                                           (uint16_t)(b[12] | b[13] << 8), b[14], b[15], b[16], b[17]};
    return 0;
}

int libusb_get_active_config_descriptor(libusb_device *d, struct libusb_config_descriptor **o) {
    (void)d;
    static const struct libusb_interface_descriptor alt = {.bLength = 9, .bDescriptorType = 4, .bNumEndpoints = 1, .bInterfaceClass = 0xFF};
    static const struct libusb_interface one = {&alt, 1};
    *o = calloc(1, sizeof **o);
    **o = (struct libusb_config_descriptor){.bLength = 9, .bDescriptorType = 2, .wTotalLength = 25, .bNumInterfaces = 1, .bConfigurationValue = 1, .bmAttributes = 0x80, .MaxPower = 250, .interface = &one};
    return 0;
}
void libusb_free_config_descriptor(struct libusb_config_descriptor *c) { free(c); }

int libusb_open(libusb_device *d, libusb_device_handle **o) {
    libusb_device_handle *h = calloc(1, sizeof *h);
    h->ctl = dial(d->path), h->data = dial(d->path);
    if (h->ctl < 0 || h->data < 0) { free(h); return LIBUSB_ERROR_NO_DEVICE; }
    h->dev = libusb_ref_device(d), h->configuration = 1;
    pthread_mutex_init(&h->lock, NULL), pthread_mutex_init(&h->data_lock, NULL);
    *o = h;
    return 0;
}

libusb_device_handle *libusb_open_device_with_vid_pid(libusb_context *c, uint16_t vid, uint16_t pid) {
    libusb_device **l;
    libusb_device_handle *h = NULL;
    libusb_get_device_list(c, &l);
    for (int i = 0; l[i] && !h; i++) {
        struct libusb_device_descriptor d;
        libusb_get_device_descriptor(l[i], &d);
        if (d.idVendor == vid && d.idProduct == pid) libusb_open(l[i], &h);
    }
    libusb_free_device_list(l, 1);
    return h;
}

void libusb_close(libusb_device_handle *h) { if (h) { close(h->ctl), close(h->data); libusb_unref_device(h->dev); free(h); } }
libusb_device *libusb_get_device(libusb_device_handle *h) { return h->dev; }
int libusb_get_configuration(libusb_device_handle *h, int *c) { *c = h->configuration; return 0; }
int libusb_set_configuration(libusb_device_handle *h, int c) { h->configuration = c; return 0; }
int libusb_claim_interface(libusb_device_handle *h, int i) { (void)h, (void)i; return 0; }
int libusb_release_interface(libusb_device_handle *h, int i) { (void)h, (void)i; return 0; }
int libusb_set_interface_alt_setting(libusb_device_handle *h, int i, int a) { (void)h, (void)i, (void)a; return 0; }
int libusb_clear_halt(libusb_device_handle *h, unsigned char e) { (void)h, (void)e; return 0; }
int libusb_reset_device(libusb_device_handle *h) { (void)h; return 0; }
int libusb_kernel_driver_active(libusb_device_handle *h, int i) { (void)h, (void)i; return 0; }
int libusb_detach_kernel_driver(libusb_device_handle *h, int i) { (void)h, (void)i; return 0; }
int libusb_attach_kernel_driver(libusb_device_handle *h, int i) { (void)h, (void)i; return 0; }
int libusb_set_auto_detach_kernel_driver(libusb_device_handle *h, int i) { (void)h, (void)i; return 0; }
unsigned char *libusb_dev_mem_alloc(libusb_device_handle *h, size_t n) { (void)h, (void)n; return NULL; }     /* callers fall back to malloc */
int libusb_dev_mem_free(libusb_device_handle *h, unsigned char *b, size_t n) { (void)h, (void)b, (void)n; return 0; }

int libusb_get_string_descriptor_ascii(libusb_device_handle *h, uint8_t i, unsigned char *o, int n) {
    if (i < 1 || i > 3) return LIBUSB_ERROR_INVALID_PARAM;
    return snprintf((char *)o, (size_t)n, "%s", h->dev->text[i - 1]);
}

int libusb_control_transfer(libusb_device_handle *h, uint8_t type, uint8_t request, uint16_t value, uint16_t index, unsigned char *data, uint16_t length, unsigned int timeout) {
    (void)timeout;
    pthread_mutex_lock(&h->lock);
    int n = talk(h->ctl, (struct ask){CONTROL, type, request, 0, value, index, length}, data);
    pthread_mutex_unlock(&h->lock);
    return n;
}

int libusb_bulk_transfer(libusb_device_handle *h, unsigned char e, unsigned char *data, int length, int *moved, unsigned int timeout) {
    (void)timeout;
    pthread_mutex_lock(&h->data_lock);
    int n = talk(h->data, (struct ask){e & 0x80 ? IN : OUT, 0, 0, e, 0, 0, (uint32_t)length}, data);
    pthread_mutex_unlock(&h->data_lock);
    if (moved) *moved = n < 0 ? 0 : n;
    return n < 0 ? n : 0;
}

struct libusb_transfer *libusb_alloc_transfer(int iso) { (void)iso; return calloc(1, sizeof(struct libusb_transfer)); }
void libusb_free_transfer(struct libusb_transfer *t) { free(t); }

/* The libraries hand their context only to the event calls, so one queue serves the process. A program may read several devices at once
 * (the KrakenSDR's five receivers): every device has at most one transfer under way, and none waits for another device's. */
int libusb_submit_transfer(struct libusb_transfer *t) {
    struct node *n = calloc(1, sizeof *n), **p;
    n->t = t;
    pthread_mutex_lock(&shared.lock);
    for (p = &shared.head; *p; p = &(*p)->next) {}
    *p = n;
    pthread_mutex_unlock(&shared.lock);
    return 0;
}

int libusb_cancel_transfer(struct libusb_transfer *t) {
    int found = LIBUSB_ERROR_NOT_FOUND;
    pthread_mutex_lock(&shared.lock);
    for (struct node *n = shared.head; n; n = n->next) if (n->t == t) n->cancelled = 1, found = 0;
    struct node *now = t->dev_handle->current;
    if (now && now->t == t) now->cancelled = 1, found = 0;
    pthread_mutex_unlock(&shared.lock);
    return found;
}

int libusb_handle_events_timeout_completed(libusb_context *c, struct timeval *tv, int *completed) {
    (void)c;
    if (completed && *completed) return 0;
    pthread_mutex_lock(&shared.lock);
    struct node *n, **p = &shared.head;
    while (*p && (*p)->t->dev_handle->current) p = &(*p)->next;
    if ((n = *p)) *p = n->next, n->t->dev_handle->current = n;
    pthread_mutex_unlock(&shared.lock);
    if (!n) {
        struct timespec nap = {0, 2000000};
        if (tv && !tv->tv_sec && tv->tv_usec < 2000) nap.tv_nsec = tv->tv_usec * 1000;
        nanosleep(&nap, NULL);
        return 0;
    }
    struct libusb_transfer *t = n->t;
    int moved = 0, r = n->cancelled ? 0 : libusb_bulk_transfer(t->dev_handle, t->endpoint, t->buffer, t->length, &moved, 0);
    pthread_mutex_lock(&shared.lock);
    t->dev_handle->current = NULL;
    t->status = n->cancelled ? LIBUSB_TRANSFER_CANCELLED : r == LIBUSB_ERROR_NO_DEVICE ? LIBUSB_TRANSFER_NO_DEVICE : r ? LIBUSB_TRANSFER_ERROR : LIBUSB_TRANSFER_COMPLETED;
    pthread_mutex_unlock(&shared.lock);
    t->actual_length = moved;
    free(n);
    t->callback(t);
    return 0;
}
int libusb_handle_events_timeout(libusb_context *c, struct timeval *tv) { return libusb_handle_events_timeout_completed(c, tv, NULL); }
int libusb_handle_events_completed(libusb_context *c, int *d) { return libusb_handle_events_timeout_completed(c, NULL, d); }
int libusb_handle_events(libusb_context *c) { return libusb_handle_events_timeout_completed(c, NULL, NULL); }
void libusb_interrupt_event_handler(libusb_context *c) { (void)c; }

const char *libusb_error_name(int e) { return e == LIBUSB_ERROR_NO_DEVICE ? "LIBUSB_ERROR_NO_DEVICE" : e ? "LIBUSB_ERROR" : "LIBUSB_SUCCESS"; }
const char *libusb_strerror(int e) { return e == LIBUSB_ERROR_NO_DEVICE ? "No such device (it may have been disconnected)" : e ? "error" : "Success"; }
