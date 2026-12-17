cmake_minimum_required(VERSION 3.16)
project(cmakeTest)
# 设置C++标准
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

option(SHADE_RAG_ONLY "Build only the shared RAG benchmark entry point" OFF)
if(SHADE_RAG_ONLY)
    add_executable(main main.cpp)
    target_compile_definitions(main PRIVATE SHADE_RAG_ONLY)
else()
    add_executable(main main.cpp SimpleIndex.cpp RsOprf.cpp RsPsi.cpp)
endif()

find_package(libOTe REQUIRED)

set(CMAKE_BUILD_TYPE Release)


target_link_libraries(main 
    oc::libOTe
    pthread
)

# set any other operties like cpp version
