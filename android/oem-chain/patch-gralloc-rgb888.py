#!/usr/bin/env python3
"""Разрешает RGB_888 с GPU-использованием в gralloc эмулятора (goldfish-opengl, gralloc 3.0).
Лаунчер Lixiang (Launcher8155F, RustUI/msdf) выделяет AHardwareBuffer 4096xN RGB_888 с usage GPU_SAMPLED_IMAGE;
стоковый goldfish возвращает UNSUPPORTED и лаунчер падает в цикле. Идемпотентно. Запуск: python3 patch-gralloc-rgb888.py /build/aosp
"""
import sys, os
root = sys.argv[1] if len(sys.argv) > 1 else '.'
def patch(rel, old, new, marker):
    p = os.path.join(root, rel); s = open(p).read()
    if marker in s: print('уже:', rel); return
    assert s.count(old) == 1, ('не найден блок в ' + rel)
    open(p, 'w').write(s.replace(old, new)); print('пропатчен:', rel)
patch('device/generic/goldfish-opengl/system/hals/allocator3.cpp',
"""        case PixelFormat::RGB_888:
            if (usage & (BufferUsage::GPU_TEXTURE |
                         BufferUsage::GPU_RENDER_TARGET |
                         BufferUsage::COMPOSER_OVERLAY |
                         BufferUsage::COMPOSER_CLIENT_TARGET)) {
                RETURN_ERROR(Error3::UNSUPPORTED);
            } else {
                bpp = 3;
                glFormat = GL_RGB;
                glType = GL_UNSIGNED_BYTE;
            }
            break;
""",
"""        case PixelFormat::RGB_888:
            // CARMEDIA: allow RGB_888 for GPU sampling (Lixiang RustUI msdf atlas)
            bpp = 3;
            glFormat = GL_RGB;
            glType = GL_UNSIGNED_BYTE;
            break;
""", 'CARMEDIA: allow RGB_888')
patch('device/generic/goldfish-opengl/system/hals/mapper3.cpp',
"""        case PixelFormat::RGB_888:
            RETURN(0 == (usage & (BufferUsage::GPU_TEXTURE |
                                  BufferUsage::GPU_RENDER_TARGET |
                                  BufferUsage::COMPOSER_OVERLAY |
                                  BufferUsage::COMPOSER_CLIENT_TARGET)));
""",
"""        case PixelFormat::RGB_888:
            RETURN(true); // CARMEDIA: RGB_888 allowed for GPU usage
""", 'CARMEDIA: RGB_888')
