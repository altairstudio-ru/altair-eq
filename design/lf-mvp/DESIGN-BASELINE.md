# DESIGN BASELINE — A5.1 (зафиксированный прототип макета)

Дата фиксации: 22 ноября 2026. Решение владельца: «Фиксируем 5.1 как прототип макета дизайна стабильной версии».
Статус: **заморожено**. Файлы эталона не перезаписываются; любое изменение оформляется новой ревизией.
Полная запись с основаниями и ограничениями: `docs/changes/2026-11-22-design-a5-1-baseline.md`.

## Эталонные файлы (SHA-256)

```
c373e82408e5d81a37007edbf946b8846d499a50f5be7ca22d4c2b858e90532f  mockup-a5-1-panel.html
f047271bd1d8e75caf191693f4eb86c959b4604921ab497c8b1a66ffb4c0c782  mockup-a5-1-panel.png
ef109a2377071bb5185ac2f6dd87370b4dbb6e4eaa81ce8151a4ba50579eb241  mockup-a5-1-panel-off.png
0532c2b654d9beac3432cf36d30b29c954a19c8ccd1777bac725736fb5c0a12e  mockup-a5-hf-components.html
a5a2006eecfdaad7afb4c1f02633ebad17d36882897459ac737353966bd56984  mockup-a5-hf-components.png
ee4cc8239a17a58562a6c3af0f7873a2a5d05de7858caf51dd1226dc710198e8  07-panel-rev-1.md
56b0c099229455f568f3308cfb1fa07460081f15f9bcba5ce2c612b4a1c7f0ef  06-variant-hf.md
90c5b20ab8bf4751a5b6c87a81b01dbd25aab61023335ca2c36871f7f974416a  mockup-a5-1-panel-crops/t1-eq-in-on.png
0da1dccdb1a0a41ccb10c713589f04fe47fb82cbb8207d96de72fb39d9baeb57  mockup-a5-1-panel-crops/t2-eq-in-off.png
772e4dc986b6285fc28f0a2a7d38833d5d41216e7610d16da7771ffc48abba3d  mockup-a5-1-panel-crops/t3-hf-band-full.png
c5833d311b3842650e058756739a08582ca1afe475eee8e596452f30e361a7a5  mockup-a5-1-panel-crops/t4-lf-band-full.png
56ac43c426ecfad88c2ad985e7da1ad4da8d35cd6808fbc3dd1a6fc887b418e1  mockup-a5-1-panel-crops/t5-master-column.png
```

Проверка целостности из этого каталога (Git Bash):

```sh
sha256sum -c - <<'EOF'
c373e82408e5d81a37007edbf946b8846d499a50f5be7ca22d4c2b858e90532f *mockup-a5-1-panel.html
f047271bd1d8e75caf191693f4eb86c959b4604921ab497c8b1a66ffb4c0c782 *mockup-a5-1-panel.png
ef109a2377071bb5185ac2f6dd87370b4dbb6e4eaa81ce8151a4ba50579eb241 *mockup-a5-1-panel-off.png
EOF
```

## Что заморожено

- Окно 960×622, двухполосный рэковый модуль: LOW-FREQUENCY SECTION сверху, HIGH-FREQUENCY SECTION снизу, справа одна общая мастер-колонка 124 px (OUTPUT TRIM, горизонтальный EQ IN).
- Компонент ручки один, два режима: плавный `angle = 135° + 27°·v`, v∈[0,10]; ступенчатый 7×45° (3/4/5/8/10/12/16 kHz) и 3×135° (5/10/20 kHz). Min внизу-слева, max внизу-справа, указатель строго на риске, частота в поле под ручкой.
- Компактный диаметр рукояток; подъём `#E3A857`, ослабление `#6FB3D2`; `SHARP` / `BROAD` у Bandwidth.
- Показания: 0–10 — два знака (`7.00`, `3.00`, `4.00`, `6.40`, `4.20`); частоты целыми (`8 kHz`, `20 kHz`, `60 Hz`); Trim — `+0.0 dB`.
- Состояния различимы не только цветом (положение рычага + жирная метка; позиция указателя + жирная метка).
- На панели нет `LF MVP`, плашек `PROPOSAL`, контролов A/B/COPY/RESET.
- Спецификация ручки для реализации — лист компонентов `mockup-a5-hf-components.*`.

## Что эта фиксация НЕ означает

- Не расширяет скоуп продукта: HF-секция в `docs/WORK_PLAN_PULTEC_MVP.md` числится поздней веткой и требует расширения `SPEC`/`STATE_FORMAT` с миграцией.
- Не подтверждает DSP, звук, АЧХ/фазу, работу в DAW и доступность скринридером — это макет, а не реализация.
- Токен `v0.2` иллюстративный: собранный и проверенный продукт — LF-only, версия 0.1.3.
- Открытые вопросы: контраст неактивных тик-меток `#7C838C` (3.71:1, класс D6), подпись `LOW + HIGH FREQUENCY SECTIONS` в шапке, дублирование версии в шапке и подвале.
