*** Comments ***
Boots the factory image of a signed build: MCUboot checks the application and starts it.
The second test replaces the application by one with the signature of another key.

HEX       factory image of the release
HEX_WRONG the same bootloader, application signed with another key

*** Settings ***
Test Setup          Reset Emulation

*** Variables ***
${HEX}              ${EMPTY}
${HEX_WRONG}        ${EMPTY}
${VERSION}          ${EMPTY}
${UART}             sysbus.usart3

*** Keywords ***
Start From Flash
    [Arguments]                 ${file}
    Execute Command             mach create
    Execute Command             machine LoadPlatformDescription @platforms/boards/nucleo_f767zi.repl
    Execute Command             sysbus LoadHEX @${file}
    Execute Command             cpu VectorTableOffset 0x8000000
    Create Terminal Tester      ${UART}
    Start Emulation

*** Test Cases ***
Bootloader Starts The Signed Application
    Start From Flash            ${HEX}
    Wait For Line On Uart       demo ${VERSION}         timeout=20
    Wait For Line On Uart       DEMO_READY count=5      timeout=5

Bootloader Refuses Another Key
    Start From Flash            ${HEX_WRONG}
    # The message shows that MCUboot ran and decided. A silent serial port would prove nothing
    Wait For Line On Uart       Image in the primary slot is not valid    timeout=20
    Should Not Be On Uart       demo ${VERSION}         timeout=5
