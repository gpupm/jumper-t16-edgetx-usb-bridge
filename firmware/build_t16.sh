#!/usr/bin/env bash
# Build EdgeTX firmware for the Jumper T16 (same options as the official t16 release).
# Usage: build_t16.sh <edgetx source dir> <build dir> [extra cmake options...]
# Example: build_t16.sh /c/Users/eu300/Documents/GitHub/edgetx-agent build-t16-agent -DAGENT=ON
set -euo pipefail
SRC="${1:?edgetx source dir}"; BUILD="${2:?build dir name}"; shift 2
TOOLS=/c/Users/eu300/tools/edgetx-build
export VIRTUAL_ENV="C:/Users/eu300/tools/edgetx-build/pyenv"
export PATH="$TOOLS/pyenv/Scripts:$TOOLS/pyenv/Lib/site-packages/clang/native:$TOOLS/arm-gnu-14.2.rel1/bin:$TOOLS/cmake-3.31.6-windows-x86_64/bin:$TOOLS/ninja:/c/msys64/ucrt64/bin:$PATH"
A="C:/Users/eu300/tools/edgetx-build/arm-gnu-14.2.rel1"
# libclang (used by EdgeTX code generators) needs a target and C/C++ headers on Windows; see pyenv sitecustomize.py
export EDGETX_CLANG_EXTRA_ARGS="--target=arm-none-eabi;-isystem;$A/arm-none-eabi/include/c++/14.2.1;-isystem;$A/arm-none-eabi/include/c++/14.2.1/arm-none-eabi;-isystem;$A/lib/gcc/arm-none-eabi/14.2.1/include;-isystem;$A/arm-none-eabi/include"
cd "$SRC"
mkdir -p "$BUILD" && cd "$BUILD"
export CC=gcc CXX=g++   # host compiler for the superbuild; the ARM sub-build uses its own toolchain file
cmake -G Ninja \
  -DPython3_EXECUTABLE="$VIRTUAL_ENV/Scripts/python.exe" -DCMAKE_BUILD_TYPE=Release -DCMAKE_RULE_MESSAGES=OFF -Wno-dev \
  -DPCB=X10 -DPCBREV=T16 -DINTERNAL_MODULE_MULTI=ON "$@" ..
cmake --build . --target arm-none-eabi-configure
cmake --build arm-none-eabi --target firmware-size
ls -la arm-none-eabi/arm-none-eabi/firmware.bin 2>/dev/null || ls -la arm-none-eabi/firmware.bin
strings -n 6 arm-none-eabi/firmware.bin 2>/dev/null | grep -m1 "edgetx-" || true
