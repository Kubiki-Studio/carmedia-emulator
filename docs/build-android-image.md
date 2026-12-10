# Сборка образа Android Automotive 11

Образ Android и приложение для Mac собираются отдельно. В этом репозитории есть конфигурация ARM64-образа и скрипт сборки. Исходники Android скачиваются из AOSP по закреплённым ревизиям `android-11.0.0_r48` (Android 11, API 30). `CarService` для открытого образа берётся из AOSP (`packages/services/Car`), а не из Android Studio SDK Manager.

| Что нужно | Что использовать |
| --- | --- |
| Собрать Android Automotive 11 из общедоступных исходников | `sync` → `build`. Открытый AAOS с платой Goldfish, тестовым мостом LiMesh и двумя патчами AOSP. Оболочки Li Auto в нём нет. |
| Запустить готовую среду Li Auto | Скачать [r113 по ссылке из README](../README.md#запуск-с-образом). |
| Собрать r114+ с оболочкой Li Auto | `build-oem`, если у вас уже есть подготовленное дерево на базе r113. Одного публичного клона для этого недостаточно. |

## Открытая сборка на своём компьютере или сервере

Нужен **Linux x86_64** (например, Ubuntu 22.04), файловая система с учётом регистра, установленный `repo` и доступ к `android.googlesource.com`. Планируйте около **400 ГБ** свободного места для исходников и результатов и **64 ГБ ОЗУ**. На Apple Silicon гостевой образ ARM64 запускается, но приведённая сборка рассчитана на Linux x86_64 из-за инструментов AOSP 11. На Mac удобнее собрать приложение локально, а образ собрать на удалённом сервере и скопировать обратно.

Установите [Repo](https://source.android.com/docs/setup/download#installing-repo) и зависимости сборки. Для Ubuntu:

```bash
sudo apt-get update
sudo apt-get install git python3 gawk curl zip unzip bc bison build-essential flex \
  g++-multilib gcc-multilib gperf lib32z1-dev lib32ncurses5-dev libncurses5 \
  libssl-dev libxml2-utils rsync xsltproc zlib1g-dev
```

На той же машине или в SSH-сессии под обычным пользователем:

```bash
git clone https://github.com/Kubiki-Studio/carmedia-emulator.git
cd carmedia-emulator
# Отдельный каталог для AOSP. При первом запуске он должен быть пустым.
JOBS=8 ./scripts/build-android-image.sh sync "$HOME/src/aosp-aaos11"
JOBS=8 ./scripts/build-android-image.sh build "$HOME/src/aosp-aaos11" "$HOME/images/aaos11-arm64.zip"

cd "$HOME/images"
sha256sum -c aaos11-arm64.zip.sha256
```

Конфигурация продукта находится в [`android/aaos11`](../android/aaos11). Скрипт накладывает публичные патчи, копирует конфигурацию и LiMesh в `device/kubiki/aaos11`, выбирает `carmedia_aaos11_arm64-userdebug` и упаковывает `system-qemu.img`, `vendor-qemu.img` и `ramdisk-qemu.img` вместе с ядром и остальными файлами гостя. Повторный запуск `build` использует существующий `out/`; укажите новое имя ZIP, чтобы не перезаписывать результат. Если доступной памяти мало, уменьшите `JOBS`.

Открытый ARM64-профиль сохраняет поддержку 32-битных компонентов Goldfish, как штатный `sdk_phone_arm64`. Поэтому он не требует переноса 32-битных HAL на 64 бита, как профиль r113.

```bash
# Только упаковка уже собранного PRODUCT_OUT, без repo и компиляции:
./scripts/build-android-image.sh package /path/to/PRODUCT_OUT "$HOME/images/aaos11-test.zip"
```

**Статус проверки:** сценарий, повторное применение патчей, упаковка и контрольная сумма проверены на тестовых файлах (`./scripts/tests/test-build-android-image.sh`). Патчи также проверены на файлах с точных ревизий AOSP. Полная сборка и загрузка открытого продукта ещё не подтверждены. Для первой проверки используйте отдельный SDK/AVD, не заменяйте установленный r113. От открытого образа не следует ожидать оболочки Li Auto, списка пользователей или раскладки дисплеев r113.

## Где менять сигналы, VHAL и CarService

| Слой | Исходники |
| --- | --- |
| Преобразование между свойствами Android и сигналами | [`VhalBridge.java`](../android/aaos11/limesh/src/com/carmedia/limesh/app/VhalBridge.java): таблицы отображения, значения и зоны (например, двери и окна). |
| Спецификация и начальные значения | [`limesh/assets`](../android/aaos11/limesh/assets): `test-signals.json` задаёт тестовые пути и типы, `seed.json` задаёт значения VSS, `vhal-preset.tsv` задаёт стартовые значения для свойств, доступных в госте. Строка пресета не регистрирует новое свойство VHAL. |
| VHAL | [`vhal-deduplicate-events.patch`](../android/patches/vhal-deduplicate-events.patch) меняет выдачу повторных событий. Конфигурацию нового свойства (тип, зоны, доступ, начальное значение) добавляйте в `hardware/interfaces/automotive/vehicle/2.0/default/impl/vhal_v2_0/DefaultConfig.h`. |
| CarService | [`car-vendor-property-groups.patch`](../android/patches/car-vendor-property-groups.patch) относит группы `0x40000000` и `0x60000000` к вендорным свойствам. Проверки разрешений CarService остаются. Исходники Android находятся в `packages/services/Car`. |
| Лаунчер Mac | `VehicleView.swift` и `VehicleControls.swift` в `apps/CarMediaEmulator/Sources/CarMediaEmulator`: элементы управления и отправка команд гостю. |

Открытый LiMesh предназначен для отдельного `userdebug`-эмулятора, не для установки на автомобиль. Он слушает `127.0.0.1:52600` внутри гостя без аутентификации: не пробрасывайте этот порт и не устанавливайте в тестовый гость недоверенные приложения. Команды через Android broadcasts и тестовый медиасервис требуют `android.permission.DUMP`. Мок заводского CarEngine и его правила SELinux не входят в открытый продукт.

Патчи можно применить отдельно после `sync`, не запуская компиляцию:

```bash
./scripts/apply-aaos11-patches.sh "$HOME/src/aosp-aaos11"
./scripts/tests/test-limesh.sh   # нужен JDK 11 или новее, полный AOSP не нужен
```

Скрипт проверяет базовые ревизии и останавливается, если контекст патча изменился. Чтобы наложить патчи **и** разложить продукт с LiMesh без компиляции, используйте `prepare`:

```bash
./scripts/build-android-image.sh prepare "$HOME/src/aosp-aaos11"
```

Изменения LiMesh вносите в community-репозиторий. Если после первой сборки копия в AOSP отличается, скрипт не перезапишет её. Сверьте изменения и обновите `device/kubiki/aaos11` перед следующим `build`. При правке платформы следуйте [порядку работы с патчами](image-development.md).

## Сборки на базе r113 из подготовленного дерева

См. [подготовку OEM-дерева](r113-source-reference.md#подготовка-отдельного-oem-дерева): зафиксированный манифест AOSP, обезличенная конфигурация продукта, выделенные патчи и проверяемый импорт разрешённых локальных компонентов.

r113 использует тот же тег AOSP, но поверх него добавлены изменения платформы, конфигурация продукта `carmedia_car_arm64` и компоненты Li Auto. Для этого режима нужен ваш собственный полностью подготовленный checkout **с изменениями r113 уже на месте**, включая модуль `PackageInstallerLixiang` и его оригинальный входной APK. Эти проверки отсекают дерево r112, но не гарантируют, что остальные файлы совпадают с релизом. Скрипт не скачивает сторонние файлы, не настраивает подпись и не экспортирует ключи. Архив r113.zip содержит результаты сборки и не заменяет входные ресурсы.

```bash
python3 scripts/check-r113-inputs.py /path/to/prepared-aosp-r113
JOBS=12 ./scripts/build-android-image.sh build-oem /path/to/prepared-aosp-r113 "$HOME/images/r114-local.zip"
```

Публичной сборки r113 с нуля пока нет. Открытые патчи и LiMesh можно использовать для разработки, но они не заменяют полный набор изменений r113. Для пересборки заводской среды нужны конфигурация продукта `device/carmedia/lixiang`, полный набор совместимых патчей платформы, вендорная конфигурация VHAL и схема сигналов, а также легально полученные заводские APK, библиотеки, шрифты и прочие ресурсы. Сторонние файлы, дампы, ключи и смешанные патчи, происхождение которых ещё не разобрано, сюда не входят. Совпадение контрольной суммы локальной сборки с опубликованным ZIP не обещается.
