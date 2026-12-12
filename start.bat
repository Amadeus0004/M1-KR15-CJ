@echo off
rem One-click start on Windows: checks tools, builds what is missing, opens the GUI.
cd /d "%~dp0"
set PYTHONUTF8=1

rem MSYS2 (g++ with OpenMP, cmake, ninja), a local Maven and Graphviz, if installed in the default places
if exist "C:\msys64\ucrt64\bin\g++.exe" set "PATH=C:\msys64\ucrt64\bin;%PATH%"
for /d %%M in ("%USERPROFILE%\tools\apache-maven-*") do set "PATH=%%M\bin;%PATH%"
if exist "C:\Program Files\Graphviz\bin\dot.exe" set "PATH=C:\Program Files\Graphviz\bin;%PATH%"
where ninja >nul 2>nul && set CMAKE_GENERATOR=Ninja
rem On Windows, MinGW's libgomp never lets the task-creating thread run tasks (2 threads = no speedup).
rem LLVM's libomp (clang++) behaves like Linux libgomp. Install: pacman -S mingw-w64-ucrt-x86_64-clang mingw-w64-ucrt-x86_64-llvm-openmp
where clang++ >nul 2>nul && set CXX=clang++

where python >nul 2>nul || (echo Python is not installed. Get it from https://www.python.org & pause & exit /b 1)
where java   >nul 2>nul || (echo Java 17+ is not installed. Get it from https://adoptium.net & pause & exit /b 1)

python -c "import matplotlib, numpy" 2>nul || python -m pip install --user numpy matplotlib

if not exist cpp\build\graph_exec.exe (
  where cmake >nul 2>nul || echo [!] CMake/g++ not found: the C++ part is skipped. Java still works.
  where cmake >nul 2>nul && cmake -S cpp -B cpp\build -DCMAKE_BUILD_TYPE=Release && cmake --build cpp\build
)
if not exist java\target\graph-exec.jar python scripts\gui.py --build-java

python scripts\gui.py
pause
