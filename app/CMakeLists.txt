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
  ui_text.cpp
  diag.cpp
)

target_include_directories(kirk-lava-lamp PRIVATE
  ${M3D_DIR}/include
  ${CMAKE_CURRENT_SOURCE_DIR}
  ${CMAKE_SOURCE_DIR}
)

target_compile_options(kirk-lava-lamp PRIVATE -O2 -G0 -Wall -fno-pic)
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

# System font (sceFont, pspfont.h). Optional: if the SDK has no pspfont.h/libpspfont, the app
# silently uses M3D's bitmap fonts instead.
set(PSPSDK_LIBDIR "$ENV{PSPDEV}/psp/sdk/lib")
set(PSPSDK_INCDIR "$ENV{PSPDEV}/psp/sdk/include")
option(KIRK_LAVA_M3D_FONT "Force M3D bitmap fonts (do not use sceFont)" OFF)
set(KIRK_FONT_LIBS "")
if(NOT KIRK_LAVA_M3D_FONT AND EXISTS "${PSPSDK_INCDIR}/pspfont.h")
  foreach(cand pspfont font)
    if(EXISTS "${PSPSDK_LIBDIR}/lib${cand}.a")
      set(KIRK_FONT_LIBS ${cand})
      break()
    endif()
  endforeach()
endif()
if(KIRK_FONT_LIBS)
  message(STATUS "sceFont: using pspfont.h + lib${KIRK_FONT_LIBS}")
else()
  message(STATUS "sceFont: pspfont.h/library not found (or disabled) -> M3D bitmap font fallback")
  target_compile_definitions(kirk-lava-lamp PRIVATE KIRK_LAVA_M3D_FONT=1)
endif()

# Exception handler (pspDebugInstallErrorHandler): OFF by default. On some SDK builds libpspdebug's
# exception.o needs sceKernelRegisterDefaultExceptionHandler and fails to link. PSPLink prints crash
# registers itself; the hang watchdog and breadcrumbs work without this. Opt in with
# -DKIRK_LAVA_EXC_HANDLER=ON (adds libpspuser after pspdebug) if your SDK links it.
option(KIRK_LAVA_EXC_HANDLER "Install the in-app exception handler (may not link on every SDK)" OFF)
set(KIRK_EXC_LIBS "")
if(KIRK_LAVA_EXC_HANDLER AND EXISTS "${PSPSDK_LIBDIR}/libpspuser.a")
  set(KIRK_EXC_LIBS pspuser)
  message(STATUS "exception handler: enabled (linking pspuser)")
else()
  message(STATUS "exception handler: disabled (default); watchdog still active")
  target_compile_definitions(kirk-lava-lamp PRIVATE KIRK_LAVA_NO_EXC_HANDLER=1)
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
  ${KIRK_FONT_LIBS}
  pspge pspdisplay pspdebug
  ${KIRK_EXC_LIBS}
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
