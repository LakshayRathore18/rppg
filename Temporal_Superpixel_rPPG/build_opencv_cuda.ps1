param([ValidateSet('configure','build','install','probe')][string]$Phase = 'configure')
$ErrorActionPreference = 'Stop'
$workspace = (Split-Path $PSScriptRoot -Parent).Replace('\', '/')
$buildRoot = (Join-Path $workspace '.cuda-build').Replace('\', '/')
$cudaRoot = (Join-Path $buildRoot 'toolkit/Library').Replace('\', '/')
$cudaPython = Join-Path $workspace '.venv-cuda/Scripts/python.exe'
$cmake = Join-Path $workspace '.venv-cuda/Scripts/cmake.exe'
$buildDirectory = Join-Path $buildRoot 'opencv-build-msvc'
$logs = Join-Path $PSScriptRoot 'outputs/stage3_1/setup'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$env:PATH = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer;$env:PATH"
# Load the selected supported compiler rather than bypassing CUDA version checks.
Import-Module (Join-Path $buildRoot 'vs2022/Common7/Tools/Microsoft.VisualStudio.DevShell.dll')
Enter-VsDevShell -VsInstallPath (Join-Path $buildRoot 'vs2022') -SkipAutomaticLocation -DevCmdArguments '-arch=amd64 -host_arch=amd64 -vcvars_ver=14.39'
$env:CUDA_PATH = $cudaRoot
$env:PATH = "$workspace\.venv-cuda\Scripts;$cudaRoot\bin;$buildRoot\toolkit\bin;$env:PATH"
$compiler = "$buildRoot/compiler/VC/Tools/MSVC/14.39.33519/bin/Hostx64/x64/cl.exe"
$env:PATH = "$(Split-Path $compiler);$env:PATH"
$env:PATH = (($env:PATH -split ';') | Where-Object { $_ -notmatch '(?i)mingw|msys' }) -join ';'
# NVIDIA's Conda layout places CCCL headers under target-specific directories.
# NVCC adds these automatically; host-only C++ files need the same search paths.
$env:INCLUDE = "$cudaRoot/include/targets/x64/cccl;$cudaRoot/include/targets/x64;$env:INCLUDE"
# Windows PowerShell wraps native stderr warnings as ErrorRecords. Keep them
# in the log, but judge native success by its actual exit code.
$ErrorActionPreference = 'Continue'
if ($Phase -eq 'configure') {
    $numpyInclude = & $cudaPython -c 'import numpy; print(numpy.get_include())'
    $base = (& $cudaPython -c 'import sys; print(sys.base_prefix)').Replace('\', '/')
    $arguments = @('-S', "$buildRoot/opencv", '-B', $buildDirectory, '-G', 'Ninja',
        '-DCMAKE_BUILD_TYPE=Release', "-DCMAKE_INSTALL_PREFIX=$buildRoot/opencv-install",
        '-DWITH_CUDA=ON', '-DCUDA_ARCH_BIN=8.6', '-DCUDA_ARCH_PTX=',
        '-DCUDA_NVCC_FLAGS=--use-local-env',
        "-DCUDA_HOST_COMPILER=$compiler",
        "-DCMAKE_C_COMPILER=$compiler", "-DCMAKE_CXX_COMPILER=$compiler",
        "-DCMAKE_ASM_COMPILER=$(Split-Path $compiler)/ml64.exe",
        "-DCUDA_TOOLKIT_ROOT_DIR=$cudaRoot", "-DCUDAToolkit_ROOT=$cudaRoot",
        "-DOPENCV_EXTRA_MODULES_PATH=$buildRoot/opencv_contrib/modules",
        '-DBUILD_LIST=core,imgproc,imgcodecs,video,videoio,python3,cudev,cudaarithm,cudaimgproc,cudaoptflow,ximgproc',
        '-DWITH_MSMF=ON', '-DWITH_FFMPEG=ON', '-DWITH_OPENCL=OFF',
        '-DCMAKE_POLICY_DEFAULT_CMP0219=NEW',
        '-DBUILD_opencv_python3=ON', "-DPYTHON3_EXECUTABLE=$cudaPython",
        "-DPYTHON3_INCLUDE_DIR=$base/include", "-DPYTHON3_LIBRARY=$base/libs/python313.lib",
        "-DPYTHON3_NUMPY_INCLUDE_DIRS=$numpyInclude",
        "-DPYTHON3_PACKAGES_PATH=$workspace/.venv-cuda/Lib/site-packages",
        '-DBUILD_TESTS=OFF', '-DBUILD_PERF_TESTS=OFF', '-DBUILD_EXAMPLES=OFF',
        '-DBUILD_JAVA=OFF', '-DWITH_CUDNN=OFF', '-DWITH_NVCUVID=OFF',
        '-DWITH_NVCUVENC=OFF', '-DWITH_NVIDIA_OPTICAL_FLOW=OFF')
    & $cmake @arguments 2>&1 | Tee-Object (Join-Path $logs 'configure.log')
} elseif ($Phase -eq 'build') {
    & $cmake --build $buildDirectory --parallel 4 2>&1 | Tee-Object (Join-Path $logs 'build.log')
} elseif ($Phase -eq 'install') {
    & $cmake --install $buildDirectory 2>&1 | Tee-Object (Join-Path $logs 'install.log')
} else {
    & "$cudaRoot/bin/nvcc.exe" --use-local-env -ccbin $compiler -arch=sm_86 "$PSScriptRoot/cuda_toolchain_probe.cu" -o "$buildRoot/cuda_toolchain_probe.exe" 2>&1 | Tee-Object (Join-Path $logs 'toolchain_probe.log')
    if ($LASTEXITCODE -eq 0) {
        & "$buildRoot/cuda_toolchain_probe.exe" 2>&1 | Tee-Object (Join-Path $logs 'toolchain_probe_result.log')
    }
}
if ($LASTEXITCODE -ne 0) { throw "CMake $Phase failed with exit $LASTEXITCODE" }
