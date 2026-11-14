# KIRK LAVA LAMP application (M3D scene + KIRK TRNG helper).
set(M3D_DIR ${CMAKE_SOURCE_DIR}/third_party/M3D)

option(KIRK_LAVA_DEV_SOFT_RNG
  "EMULATOR/DEV ONLY: fall back to a software PRNG (shown in red) if KIRK is unavailable" OFF)
option(KIRK_LAVA_NO_LIGHT_ATT
  "Skip the sceGuLightAtt() distance falloff (try this if lighting looks wrong)" OFF)

add_executable(kirk-lava-lamp
  main.cpp
  kirk_feed.cpp
  lava.cpp
  scene.cpp
  hud.cpp
)

target_include_directories(kirk-lava-lamp PRIVATE
  ${M3D_DIR}/include
  ${CMAKE_CURRENT_SOURCE_DIR}
  ${CMAKE_SOURCE_DIR}
)

target_compile_options(kirk-lava-lamp PRIVATE -O2 -G0 -Wall -fno-pic -g3)
target_compile_options(kirk-lava-lamp PRIVATE
  $<$<COMPILE_LANGUAGE:CXX>:-fno-rtti>
  $<$<COMPILE_LANGUAGE:CXX>:-fno-exceptions>
)
target_compile_definitions(kirk-lava-lamp PRIVATE _PSP_FW_VERSION=660)

if(KIRK_LAVA_DEV_SOFT_RNG)
  target_compile_definitions(kirk-lava-lamp PRIVATE KIRK_LAVA_DEV_SOFT_RNG=1)
  message(WARNING "KIRK_LAVA_DEV_SOFT_RNG=ON: this build can run WITHOUT the KIRK hardware RNG")
endif()
if(KIRK_LAVA_NO_LIGHT_ATT)
  target_compile_definitions(kirk-lava-lamp PRIVATE KIRK_LAVA_NO_LIGHT_ATT=1)
endif()

# Link order matters: our KIRK lib, then M3D (OSLib+AMGLib+Bullet), then its dependencies
# (same list as the M3D samples).
target_link_libraries(kirk-lava-lamp
  kirk-kcall-lib
  ${M3D_DIR}/lib/libM3D.a
  png z m stdc++
  pspjpeg pspmpeg pspmpegbase psphprm pspsdk pspctrl pspumd psprtc psppower pspgu pspgum
  pspaudiolib pspaudio pspaudiocodec psphttp pspssl pspwlan
  pspnet_adhocmatching pspnet_adhoc pspnet_adhocctl
  pspge pspdisplay pspdebug
)

if(BUILD_PSPLINK)
  target_compile_definitions(kirk-lava-lamp PRIVATE KIRK_PSPLINK_HOST0=1)
  create_pbp_file(TARGET kirk-lava-lamp TITLE "KIRK LAVA LAMP"
                  ICON_PATH ${CMAKE_SOURCE_DIR}/resources/ICON0.PNG BUILD_PRX)
else()
  target_compile_definitions(kirk-lava-lamp PRIVATE KIRK_STANDALONE=1)
  create_pbp_file(TARGET kirk-lava-lamp TITLE "KIRK LAVA LAMP"
                  ICON_PATH ${CMAKE_SOURCE_DIR}/resources/ICON0.PNG)
endif()
