*** Comments ***
Boots the firmware in Renode and reads its serial port.
The template sets the variables: ELF, VERSION, BUILD, BOARD, and HEX for a build with MCUboot.

*** Settings ***
Test Setup          Reset Emulation

*** Variables ***
${ELF}              ${EMPTY}
${HEX}              ${EMPTY}
${VERSION}          ${EMPTY}
# The Nucleo board connects this port to its USB plug
${UART}             sysbus.usart3

*** Keywords ***
Load Firmware
    Execute Command             mach create
    Execute Command             machine LoadPlatformDescription @platforms/boards/nucleo_f767zi.repl
    IF    $HEX != ''
        # Bootloader and application, as they are in the flash of a new device
        Execute Command             sysbus LoadHEX @${HEX}
        Execute Command             cpu VectorTableOffset 0x8000000
    ELSE
        Execute Command             sysbus LoadELF @${ELF}
    END

*** Test Cases ***
Boots And Reports Its Version
    Load Firmware
    Create Terminal Tester      ${UART}
    Start Emulation
    Wait For Line On Uart       demo ${VERSION}         timeout=20
    Wait For Line On Uart       DEMO_READY count=5      timeout=5
