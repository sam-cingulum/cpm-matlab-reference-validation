#define _GNU_SOURCE
#include <dlfcn.h>
#include <link.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <stdint.h>
#include "mex.h"

/* Inspect loaded objects only. RTLD_NOLOAD is required; no setters, no MKL link. */
struct query { const char *name; void *fn; char provider[PATH_MAX]; int ambiguous; };
enum { QUERY_COUNT = 4 };
struct probe { FILE *out; const char *root; struct query q[QUERY_COUNT]; };

static int inside_root(const char *path, const char *root) {
    size_t n = strlen(root);
    return strncmp(path, root, n) == 0 && path[n] == '/';
}

static int eligible(const char *path, const char *root) {
    const char *base = strrchr(path, '/');
    return inside_root(path, root) && base &&
        (strstr(base, "mkl") || strstr(base, "mwblas"));
}

static void identity(FILE *out, const char *path) {
    struct stat st;
    if (stat(path, &st) == 0)
        fprintf(out, "library\t%s\t%llu\t%llu\t%llu\n", path,
            (unsigned long long)st.st_dev, (unsigned long long)st.st_ino,
            (unsigned long long)st.st_size);
}

/* Verify the queried symbol address is backed by the same device/inode. */
static int mapped_identity(const void *address, const char *path) {
    struct stat st;
    if (stat(path,&st) != 0) return 0;
    FILE *maps=fopen("/proc/self/maps","r");
    if (!maps) return 0;
    char line[4096]; int found=0;
    while (fgets(line,sizeof(line),maps)) {
        unsigned long lo,hi,offset,inode; unsigned int maj,min; char perms[5];
        if (sscanf(line,"%lx-%lx %4s %lx %x:%x %lu",&lo,&hi,perms,&offset,&maj,&min,&inode)!=7) continue;
        if ((uintptr_t)address >= lo && (uintptr_t)address < hi) {
            found=inode==(unsigned long)st.st_ino && maj==major(st.st_dev) && min==minor(st.st_dev);
            break;
        }
    }
    fclose(maps); return found;
}

static int loaded(struct dl_phdr_info *info, size_t size, void *data) {
    (void)size;
    struct probe *p = data;
    char path[PATH_MAX];
    if (!info->dlpi_name || !*info->dlpi_name ||
        !realpath(info->dlpi_name, path) || !eligible(path, p->root)) return 0;
    identity(p->out, path);
    void *h = dlopen(info->dlpi_name, RTLD_LAZY | RTLD_NOLOAD);
    if (!h) { fprintf(p->out, "noload_unavailable\t%s\n", path); return 0; }
    for (int i = 0; i < QUERY_COUNT; ++i) {
        struct query *q = &p->q[i];
        void *fn = dlsym(h, q->name);
        Dl_info provider;
        char resolved[PATH_MAX];
        if (!fn || !dladdr(fn, &provider) || !provider.dli_fname ||
            !realpath(provider.dli_fname, resolved) || !eligible(resolved, p->root) || !mapped_identity(fn,resolved)) continue;
        if (q->fn && q->fn != fn) { q->ambiguous = 1; continue; }
        q->fn = fn;
        snprintf(q->provider, sizeof(q->provider), "%s", resolved);
    }
    dlclose(h);
    return 0;
}

static void env_value(FILE *out, const char *key) {
    const char *v = getenv(key);
    const char *safe = !v ? "<unset>" : !*v ? "<empty>" :
        (!strcmp(v,"1") || !strcmp(v,"0") || !strcmp(v,"COMPATIBLE")) ? v : "<unexpected redacted>";
    fprintf(out, "native_getenv\t%s\t%s\n", key, safe);
}

static void run_probe(FILE *out, const char *root) {
    struct probe p = { .out=out, .root=root,
        .q={{.name="MKL_Get_Max_Threads"}, {.name="MKL_Domain_Get_Max_Threads"},
            {.name="MKL_Get_Dynamic"}, {.name="MKL_Get_Version_String"}} };
    env_value(out,"MKL_NUM_THREADS"); env_value(out,"OMP_NUM_THREADS");
    env_value(out,"MKL_CBWR"); env_value(out,"MKL_VERBOSE");
    dl_iterate_phdr(loaded, &p);
    for (int i=0; i<QUERY_COUNT; ++i) {
        struct query *q=&p.q[i];
        if (!q->fn || q->ambiguous) {
            fprintf(out,"query_unavailable\t%s\t%s\n",q->name,q->ambiguous?"ambiguous":"missing");
            continue;
        }
        identity(out,q->provider);
        /* Exact case-sensitive C API names are required. Lowercase exports can
         * use the Fortran pointer ABI even when C headers define lowercase macros.
         * MKL_DOMAIN_BLAS = 1 per the public MKL service API. */
        if (i == 3) {
            char version[512] = {0};
            ((void (*)(char *, int))q->fn)(version, (int)sizeof(version));
            version[sizeof(version)-1] = '\0';
            for (char *c=version; *c; ++c) {
                if (*c < 32 || *c > 126) *c = ' ';
            }
            fprintf(out,"query\t%s\t%s\t%s\n",q->name,version,q->provider);
        } else {
            int value = i==1 ? ((int (*)(int))q->fn)(1) : ((int (*)(void))q->fn)();
            fprintf(out,"query\t%s\t%d\t%s\n",q->name,value,q->provider);
        }
    }
    env_value(out,"MKL_NUM_THREADS");
}

void mexFunction(int nlhs, mxArray *plhs[], int nrhs, const mxArray *prhs[]) {
    (void)plhs;
    if (nlhs || nrhs != 2 || !mxIsChar(prhs[0]) || !mxIsChar(prhs[1]))
        mexErrMsgIdAndTxt("CPM:ProbeArgs","Expected MATLAB root and log path.");
    char *root=mxArrayToString(prhs[0]);
    char *log=mxArrayToString(prhs[1]);
    char resolved[PATH_MAX];
    if (!root || !log || !realpath(root,resolved)) mexErrMsgIdAndTxt("CPM:ProbePath","Invalid path.");
    FILE *out=fopen(log,"a");
    if (!out) mexErrMsgIdAndTxt("CPM:ProbeLog","Cannot open diagnostic log.");
    run_probe(out,resolved);
    fclose(out); mxFree(root); mxFree(log);
}
