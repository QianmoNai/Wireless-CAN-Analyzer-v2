#pragma once
int xTaskCreate(void (*fn)(void *),const char *name,unsigned stack,void *arg,unsigned priority,void *task);
void vTaskDelay(unsigned ticks);
