# KIRK LAVA LAMP application (M3D scene + KIRK TRNG helper).
set(M3D_DIR ${CMAKE_SOURCE_DIR}/third_party/M3D)

option(KIRK_LAVA_DEV_SOFT_RNG
  "EMULATOR/DEV ONLY: fall back to a software PRNG (shown in red) if KIRK is unavailable" OFF)
option(KIRK_LAVA_NO_KIRK
  "TEMP / PPSSPP ONLY: KIRK is switched off. kcall.prx is never loaded, KIRK is never called, the lamp runs on a software PRNG (HUD shows it as such)" OFF)
option(KIRK_LAVA_NO_LIGHT_ATT
  "Skip the sceGuLightAtt() distance falloff (try this if lighting looks wrong)" OFF)

# Compiled once, linked twice: an ELF-backed EBOOT.PBP and a standalone PRX.
add_library(kirk-lava-lamp-objs OBJECT
  main.cpp
  kirk_feed.cpp
  lava.cpp
  scene.cpp
  girl.cpp
  hud.cpp
  perf.cpp
  cull.cpp
)

target_include_directories(kirk-lava-lamp-objs PRIVATE
  ${M3D_DIR}/include
  ${CMAKE_CURRENT_SOURCE_DIR}
  ${CMAKE_SOURCE_DIR}
)

target_compile_options(kirk-lava-lamp-objs PRIVATE -O2 -G0 -Wall -fno-pic -g3)
target_compile_options(kirk-lava-lamp-objs PRIVATE
  $<$<COMPILE_LANGUAGE:CXX>:-fno-rtti>
  $<$<COMPILE_LANGUAGE:CXX>:-fno-exceptions>
)
target_compile_definitions(kirk-lava-lamp-objs PRIVATE _PSP_FW_VERSION=660)

if(KIRK_LAVA_DEV_SOFT_RNG)
  target_compile_definitions(kirk-lava-lamp-objs PRIVATE KIRK_LAVA_DEV_SOFT_RNG=1)
  message(WARNING "KIRK_LAVA_DEV_SOFT_RNG=ON: this build can run WITHOUT the KIRK hardware RNG")
endif()
if(KIRK_LAVA_NO_KIRK)
  target_compile_definitions(kirk-lava-lamp-objs PRIVATE KIRK_LAVA_NO_KIRK=1 KIRK_LAVA_DEV_SOFT_RNG=1)
  message(WARNING "KIRK_LAVA_NO_KIRK=ON: KIRK is OFF in this build (PPSSPP / temp build)")
endif()
if(KIRK_LAVA_NO_LIGHT_ATT)
  target_compile_definitions(kirk-lava-lamp-objs PRIVATE KIRK_LAVA_NO_LIGHT_ATT=1)
endif()

# Link order matters: our KIRK lib, then M3D (OSLib+AMGLib+Bullet), then its dependencies
# (same list as the M3D samples).
set(APP_LIBS
  kirk-kcall-lib
  ${M3D_DIR}/lib/libM3D.a
  png z m stdc++
  pspjpeg pspmpeg pspmpegbase psphprm pspsdk pspctrl pspumd psprtc psppower pspgu pspgum
  pspaudiolib pspaudio pspaudiocodec psphttp pspssl pspwlan
  pspnet_adhocmatching pspnet_adhoc pspnet_adhocctl
  pspge pspdisplay pspdebug
)

# Outputs land in build/eboot/EBOOT.PBP and build/prx/kirk-lava-lamp.prx; build.sh packs them.
function(add_eboot)
  add_executable(kirk-lava-lamp $<TARGET_OBJECTS:kirk-lava-lamp-objs>)
  set_target_properties(kirk-lava-lamp PROPERTIES
    LINKER_LANGUAGE CXX
    RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/eboot)
  target_link_libraries(kirk-lava-lamp ${APP_LIBS})
  create_pbp_file(TARGET kirk-lava-lamp TITLE "KIRK LAVA LAMP"
                  ICON_PATH ${CMAKE_SOURCE_DIR}/resources/ICON0.PNG)
endfunction()

function(add_prx)
  add_executable(kirk-lava-lamp-prx $<TARGET_OBJECTS:kirk-lava-lamp-objs>)
  set_target_properties(kirk-lava-lamp-prx PROPERTIES
    OUTPUT_NAME kirk-lava-lamp
    LINKER_LANGUAGE CXX
    RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/prx)
  target_link_libraries(kirk-lava-lamp-prx ${APP_LIBS})
  create_pbp_file(TARGET kirk-lava-lamp-prx TITLE "KIRK LAVA LAMP"
                  ICON_PATH ${CMAKE_SOURCE_DIR}/resources/ICON0.PNG BUILD_PRX)
endfunction()

add_eboot()
add_prx()
