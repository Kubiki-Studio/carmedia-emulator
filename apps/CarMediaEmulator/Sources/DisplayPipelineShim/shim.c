#include "DisplayPipelineShim.h"
#include <sys/mman.h>

int cme_shm_open(const char *name, int oflag, mode_t mode) {
    return shm_open(name, oflag, mode);
}
