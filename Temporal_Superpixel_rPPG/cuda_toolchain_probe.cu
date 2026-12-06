#include <cuda_runtime.h>
#include <cstdio>
#include <string>
__global__ void increment(int* value) { *value += 1; }
int main() {
    int count = 0, chosen = -1;
    if (cudaGetDeviceCount(&count) != cudaSuccess) return 1;
    for (int i = 0; i < count; ++i) {
        cudaDeviceProp p;
        if (cudaGetDeviceProperties(&p, i) != cudaSuccess) return 2;
        if (std::string(p.name).find("RTX 3050") != std::string::npos) chosen = i;
    }
    if (chosen < 0 || cudaSetDevice(chosen) != cudaSuccess) return 3;
    int* device = nullptr;
    int actual = 41;
    if (cudaMalloc(&device, sizeof(int)) != cudaSuccess) return 4;
    if (cudaMemcpy(device, &actual, sizeof(int), cudaMemcpyHostToDevice) != cudaSuccess) return 5;
    increment<<<1, 1>>>(device);
    if (cudaGetLastError() != cudaSuccess || cudaDeviceSynchronize() != cudaSuccess) return 6;
    if (cudaMemcpy(&actual, device, sizeof(int), cudaMemcpyDeviceToHost) != cudaSuccess) return 7;
    cudaFree(device);
    std::printf("CUDA kernel observed result: %d; selected RTX 3050 CUDA index: %d\n", actual, chosen);
    return actual == 42 ? 0 : 8;
}
