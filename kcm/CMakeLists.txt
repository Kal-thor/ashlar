cmake_minimum_required(VERSION 3.20)
project(kcm_ashlar VERSION 1.0)

find_package(ECM 6.0 REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})

include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)

find_package(Qt6 REQUIRED COMPONENTS Core Gui Quick DBus)
find_package(KF6 REQUIRED COMPONENTS KCMUtils Config CoreAddons I18n Service GlobalAccel Package)

# Builds the plugin, embeds ui/*.qml, installs to plasma/kcms/systemsettings,
# and generates a .desktop file so the page is searchable from the launcher.
kcmutils_add_qml_kcm(kcm_ashlar SOURCES ashlar.cpp ashlar.h)

target_link_libraries(kcm_ashlar PRIVATE
    Qt6::Gui Qt6::Quick Qt6::DBus
    KF6::KCMUtilsQuick KF6::ConfigCore KF6::CoreAddons KF6::I18n KF6::Service KF6::GlobalAccel KF6::Package)

if(BUILD_TESTING)
    find_package(Qt6 REQUIRED COMPONENTS Test)
    add_executable(backend_test tests/backend_test.cpp ashlar.cpp ashlar.h)
    target_include_directories(backend_test PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
    target_compile_definitions(backend_test PRIVATE SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}")
    target_compile_options(backend_test PRIVATE -UQT_NO_CAST_FROM_ASCII -UQT_NO_CAST_TO_ASCII)
    target_link_libraries(backend_test PRIVATE Qt6::Test Qt6::Gui Qt6::Quick Qt6::DBus
        KF6::KCMUtilsQuick KF6::ConfigCore KF6::CoreAddons KF6::I18n KF6::Service KF6::GlobalAccel KF6::Package)
    add_test(NAME backend COMMAND bash ${CMAKE_CURRENT_SOURCE_DIR}/tests/run-backend.sh $<TARGET_FILE:backend_test>)

    # QML unit tests (offscreen): the Theme Manager view and the theme picker grid/tabs.
    find_program(QMLTESTRUNNER qmltestrunner HINTS /usr/lib/qt6/bin ${QT6_INSTALL_PREFIX}/lib/qt6/bin)
    if(QMLTESTRUNNER)
        add_test(NAME thememanager_qml COMMAND ${QMLTESTRUNNER} -input ${CMAKE_CURRENT_SOURCE_DIR}/tests/tst_thememanager.qml)
        add_test(NAME themepicker_qml COMMAND ${QMLTESTRUNNER} -input ${CMAKE_CURRENT_SOURCE_DIR}/../tools/themepicker/tst_themepicker.qml)
        # the shared menu animation and the power menu card under it
        add_test(NAME overlayanim_qml COMMAND ${QMLTESTRUNNER} -input ${CMAKE_CURRENT_SOURCE_DIR}/../tools/overlay/tst_overlayanim.qml)
        add_test(NAME powermenu_qml COMMAND ${QMLTESTRUNNER} -input ${CMAKE_CURRENT_SOURCE_DIR}/../tools/power/tst_powermenu.qml)
        add_test(NAME keybindbackup_qml COMMAND ${QMLTESTRUNNER} -input ${CMAKE_CURRENT_SOURCE_DIR}/tests/tst_keybindbackup.qml)
        set_tests_properties(thememanager_qml themepicker_qml overlayanim_qml powermenu_qml keybindbackup_qml PROPERTIES
            ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_NO_XDG_DESKTOP_PORTAL=1" TIMEOUT 180)
    endif()
endif()
