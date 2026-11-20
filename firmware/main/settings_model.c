#include "settings_model.h"

void ui_set_mode(ui_model_t *ui, unsigned mode)
{
    ui->wifi = mode == 1;
    ui->usb = mode == 4;
    ui->dual_role = mode == 2 || mode == 3 ? mode - 1 : 0;
}

void ui_cycle_mode(ui_model_t *ui)
{
    // Indexed by transport ID. Physical order: BLE, Wi-Fi, USB, dual A, dual B.
    static const uint8_t next_mode[] = {1, 4, 3, 0, 2};
    ui_set_mode(ui, next_mode[ui_mode(ui)]);
}

void ui_model_init(ui_model_t *ui, uint32_t stored)
{
    *ui = (ui_model_t){.brightness = 60, .sound = true, .volume = UI_VOLUME_HIGH, .uart_baud = UI_UART_BAUD_DEFAULT};
    bool usb_version = (stored >> 24) == 7;
    bool modern = (stored >> 24) == 6 || usb_version;
    unsigned version = modern ? 5 : stored >> 16;
    if (modern && ((stored & (usb_version ? 0x00c00000u : 0x00e00000u)) || ((stored >> 17) & 15) >= UI_UART_BAUD_COUNT)) return;
    if (version < 1 || version > 5 || (stored & 255) < 10 || (stored & 255) > 100 ||
        (stored & (version == 1 ? 0xfc00u : version == 2 ? 0xf800u : version == 3 ? 0xf000u : version == 4 ? 0xc000u : 0)) ||
        (version >= 4 && ((stored >> 12) & 3) >= UI_VOLUME_COUNT) || (version == 5 && ((stored >> 14) & 3) > 2)) return;
    ui->uart = modern && (stored & 0x10000u);
    if (modern) ui->uart_baud = (stored >> 17) & 15;
    ui->wifi = version >= 3 && (stored & 0x800u);
    if (version >= 4) ui->volume = (stored >> 12) & 3;
    if (version == 5) ui->dual_role = (stored >> 14) & 3;
    ui->usb = usb_version && (stored & 0x200000u);
    if (ui->usb) ui->dual_role = 0;
    if (ui->dual_role || ui->usb) ui->wifi = false;
    ui->brightness = stored & 255;
    ui->sound = (stored & 0x100) != 0;
    // v1 stored a 180-degree boolean; do not reinterpret it as 90 degrees.
    ui->rotation = version == 1 ? ((stored & 0x200) ? UI_ROTATION_180 : UI_ROTATION_0) : (stored >> 9) & 3;
}
uint32_t ui_model_settings(const ui_model_t *ui)
{
    return 0x07000000u | (ui->usb ? 0x200000u : 0) | ((uint32_t)ui->uart_baud << 17) | (ui->uart ? 0x10000u : 0) | ((uint32_t)ui->dual_role << 14) | ((uint32_t)ui->volume << 12) | (ui->wifi ? 0x800u : 0) |
        ui->brightness | (ui->sound ? 0x100u : 0) | ((ui->rotation & 3u) << 9);
}
