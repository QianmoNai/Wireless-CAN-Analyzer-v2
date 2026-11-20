#pragma once
#include <stdbool.h>
#include <stdint.h>
// Preserve the existing packed NVS fields for upgrades; no panel hardware.
enum { UI_UART_BAUD_COUNT = 8, UI_UART_BAUD_DEFAULT = 4 };
enum { UI_VOLUME_LOW, UI_VOLUME_MEDIUM, UI_VOLUME_HIGH, UI_VOLUME_COUNT };
enum { UI_ROTATION_0, UI_ROTATION_90, UI_ROTATION_180, UI_ROTATION_270 };
typedef struct {
    uint8_t page, selected, brightness, rotation, volume, dual_role, uart_baud;
    bool sound, editing, wifi, link_menu, uart, usb;
} ui_model_t;
void ui_model_init(ui_model_t *ui, uint32_t stored);
uint32_t ui_model_settings(const ui_model_t *ui);
static inline unsigned ui_mode(const ui_model_t *ui) { return ui->usb ? 4u : ui->dual_role ? ui->dual_role+1u : (unsigned)ui->wifi; }
void ui_set_mode(ui_model_t *ui, unsigned mode);
void ui_cycle_mode(ui_model_t *ui);
static inline uint32_t ui_uart_baud(const ui_model_t *ui) {
    const uint32_t rates[]={9600,19200,38400,57600,115200,230400,460800,921600};
    return rates[ui->uart_baud<UI_UART_BAUD_COUNT?ui->uart_baud:UI_UART_BAUD_DEFAULT];
}
