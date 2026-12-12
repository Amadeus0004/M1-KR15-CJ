cmake_minimum_required(VERSION 3.16)
project(graph_exec CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
set(CMAKE_CXX_FLAGS_RELEASE "-O2")

find_package(OpenMP REQUIRED)
include(CheckCXXSourceCompiles)
set(CMAKE_REQUIRED_FLAGS ${OpenMP_CXX_FLAGS})
check_cxx_source_compiles("
int main() {
  char t[4] = {0, 0, 0, 0};
  char* d[2] = {t, t + 1};
  int n = 2;
  #pragma omp parallel
  #pragma omp single
  {
    #pragma omp task depend(iterator(j = 0 : n), in: *d[j]) depend(out: t[3])
    t[3] = 1;
  }
  return t[3] - 1;
}" DAG_HAVE_DEPEND_ITERATOR)
unset(CMAKE_REQUIRED_FLAGS)

option(DAG_FORCE_JOIN "Build without depend iterator support" OFF)
option(DAG_TSAN "Build with ThreadSanitizer" OFF)

add_library(dagcore STATIC
  src/graph.cpp src/analyzer.cpp src/abstract_work.cpp src/traffic.cpp src/network_work.cpp src/executor.cpp)
target_include_directories(dagcore PUBLIC src)
target_compile_options(dagcore PUBLIC -Wall -Wextra)
target_link_libraries(dagcore PUBLIC OpenMP::OpenMP_CXX)
if(DAG_HAVE_DEPEND_ITERATOR AND NOT DAG_FORCE_JOIN)
  target_compile_definitions(dagcore PUBLIC DAG_HAVE_DEPEND_ITERATOR)
endif()
if(DAG_TSAN)
  target_compile_options(dagcore PUBLIC -fsanitize=thread -g)
  target_link_options(dagcore PUBLIC -fsanitize=thread)
endif()

add_executable(graph_exec src/main.cpp)
target_link_libraries(graph_exec PRIVATE dagcore)

add_executable(graph_tests tests/test_main.cpp)
target_link_libraries(graph_tests PRIVATE dagcore)
target_compile_definitions(graph_tests PRIVATE DAG_SOURCE_DIR="${CMAKE_SOURCE_DIR}/..")
