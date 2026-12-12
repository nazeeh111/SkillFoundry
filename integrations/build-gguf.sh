#!/bin/sh
# From a trusted project checkout. Nothing is installed globally.
set -eu
pin=1579b02545274244eb159d204218d8dfab37baf0
root=$(pwd)
src="$root/work/upstream/llama"
build="$root/work/build/cpp"
mkdir -p work/upstream work/bin
if ! test -e "$src"; then
    git clone --quiet --depth 1 --no-checkout --branch v1.1.1 \
        https://github.com/ggml-org/llama.cpp.git "$src"
    git -C "$src" sparse-checkout set --cone cmake include ggml src vendor licenses
    git -C "$src" checkout --quiet --detach "$pin"
fi
test "$(git -C "$src" rev-parse HEAD)" = "$pin"
git -C "$src" diff --quiet HEAD -- CMakeLists.txt include src cmake ggml vendor
cmake_bin=${CMAKE:-cmake}
"$cmake_bin" -S "$src" -B "$build" -DCMAKE_BUILD_TYPE=Release \
    -DLLAMA_BUILD_COMMON=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TESTS=OFF \
    -DLLAMA_BUILD_TOOLS=OFF -DLLAMA_BUILD_SERVER=OFF -DLLAMA_BUILD_APP=OFF \
    -DGGML_METAL_EMBED_LIBRARY=ON -DGGML_OPENMP=OFF -DGGML_NATIVE=ON \
    -DGGML_CCACHE=OFF -DBUILD_SHARED_LIBS=ON
"$cmake_bin" --build "$build" --target llama -j "${JOBS:-2}"
"${CXX:-c++}" -O2 -std=c++17 -Wall -Wextra -I"$src/include" -I"$src/ggml/include" \
    integrations/gguf.cpp -L"$build/bin" -Wl,-rpath,"$build/bin" -lllama -o work/bin/sf-gguf
