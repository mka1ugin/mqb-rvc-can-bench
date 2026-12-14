# Ракурс 2 (параллельная парковка) — что реально нужно

## Симптом

`VPS_Display … 02` → *Process stopped. Please restart parking process.*

## Результат minimize (ветка `temp/view2-park-signals`)

Полный реплей окон view02 из `switch_modes` держит картинку долго.
Бинарный поиск по ID (с зацикливанием окон):

| Набор | Результат |
|-------|-----------|
| static Parkhilfe / 3DC / 663 | FAIL |
| core + ESP-кластер (FD/101/…) | ~5–8 с |
| HALF2 целиком | PASS |
| HALF2 только BAP (в т.ч. OPS 0x0A) | FAIL ~3 с |
| HALF2 non-BAP | PASS |
| → `0x481`+`0x65D` | PASS на `0x65D` |
| **только `0x65D` (+ base с ESP-кластером)** | **PASS** |
| только `0x481` | FAIL |

Дальше (поверх `base = core+0x65D`, без restbus) — сужение ESP-кластера:

| Набор | Результат |
|-------|-----------|
| + FD/101/107 | FAIL |
| + 147/116/40 | PASS |
| + только 147 | FAIL |
| + 116/40 | PASS |
| **+ только `0x116`** | **PASS** |

### Ключи: `0x65D` ESP_20 + `0x116` ESP_10

**ESP_20** (`0x65D`) — `encode_esp20` / `Esp20`:

| Сигнал (opendbc) | Стенд |
|------------------|-------|
| COUNTER @8:4 | 0…15 |
| BR_Systemart @12:2 | 3 |
| ESP_Zaehnezahl @16:8 | `0x2B` |
| ESP_Charisma_FahrPr / Status | 2 / 1 |
| gap @48:3 | 2 (bit49 из трассы) |
| BR_Reifenumfang @52:12 | 2056 mm |
| CHECKSUM | CRC8H2F + XOR-таблица |

**ESP_10** (`0x116`) — `encode_esp10` / `Esp10`:

| Сигнал | Стенд (view02) |
|--------|----------------|
| COUNTER | 0…15 |
| Wegimpuls VL/VR/HL | 0 |
| Wegimpuls HR | 4 |
| Fahrtrichtung ×4 | 3 (Init) |
| CHECKSUM | CRC8H2F, XOR=`0xAC` |

GUI при **виде 2** шлёт оба осознанно. Не restbus кластера.

## Что это значит

Это **не** BAP парктроника (LSG OPS `0x0A`). Камере для параллельной нужны живые **ESP_20 и ESP_10** (валидный CRC/счётчик). Без них процесс на OSD «умирает».

Полный PLA с ультразвуком — отдельная тема.

`main` не трогаем до явного merge.
