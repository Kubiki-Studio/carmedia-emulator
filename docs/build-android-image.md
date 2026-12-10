# Сборка образа Android Automotive 11

Образ Android и приложение для Mac собираются отдельно. В этом репозитории есть конфигурация ARM64-образа и скрипт сборки. Исходники Android скачиваются из AOSP по тегу `android-11.0.0_r48` (Android 11, API 30). `CarService` для открытого образа берётся из AOSP (`packages/services/Car`), а не из Android Studio SDK Manager.

| Что нужно | Что использовать |
| --- | --- |
| Собрать Android Automotive 11 из общедоступных исходников | `sync` → `build`. Открытый AAOS с платой Goldfish, без оболочки Li Auto и без интеграций r113. |
| Запустить готовую среду Li Auto | Скачать [r113 по ссылке из README](../README.md#запуск-с-образом). |
| Пересобрать r113 на своём сервере | `build-r113`, если у вас уже есть подготовленное дерево исходников r113. Одного публичного клона для этого недостаточно. |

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
git switch build/aaos11-image

# Отдельный каталог для AOSP. При первом запуске он должен быть пустым.
JOBS=8 ./scripts/build-android-image.sh sync "$HOME/src/aosp-aaos11"
JOBS=8 ./scripts/build-android-image.sh build "$HOME/src/aosp-aaos11" "$HOME/images/aaos11-arm64.zip"

cd "$HOME/images"
sha256sum -c aaos11-arm64.zip.sha256
```

Конфигурация продукта находится в [`android/aaos11`](../android/aaos11). Скрипт выбирает `carmedia_aaos11_arm64-userdebug` и упаковывает `system-qemu.img`, `vendor-qemu.img` и `ramdisk-qemu.img` вместе с ядром и остальными файлами гостя. Повторный запуск `build` использует существующий `out/`; укажите новое имя ZIP, чтобы не перезаписывать результат. Если доступной памяти мало, уменьшите `JOBS`.

```bash
# Только упаковка уже собранного PRODUCT_OUT, без repo и компиляции:
./scripts/build-android-image.sh package /path/to/PRODUCT_OUT "$HOME/images/aaos11-test.zip"
```

**Статус проверки:** запуск сценария, упаковка и контрольная сумма проверены на тестовых файлах (`./scripts/tests/test-build-android-image.sh`). Полная сборка и загрузка открытого продукта ещё не подтверждены. Для первой проверки используйте отдельный SDK/AVD, не заменяйте установленный r113. От открытого образа не следует ожидать оболочки Li Auto, списка пользователей или раскладки дисплеев r113.

## Пересборка r113 из подготовленного дерева

r113 использует тот же тег AOSP, но поверх него добавлены изменения платформы, конфигурация продукта `carmedia_car_arm64` и компоненты Li Auto. Для этого режима нужен ваш собственный полностью подготовленный checkout **с изменениями r113 уже на месте**, включая модуль `PackageInstallerLixiang` и его оригинальный входной APK. Эти проверки отсекают дерево r112, но не гарантируют, что остальные файлы совпадают с релизом. Скрипт не скачивает сторонние файлы, не настраивает подпись и не экспортирует ключи. Архив r113.zip содержит результаты сборки и не заменяет входные ресурсы.

```bash
JOBS=12 ./scripts/build-android-image.sh build-r113 /path/to/prepared-aosp-r113 "$HOME/images/r113-local.zip"
```

Публичной сборки r113 с нуля пока нет. Для неё требуется отдельно проверить и опубликовать собственные изменения платформы, составить точный список внешних входных файлов с контрольными суммами и проверить пересборку в чистом дереве. APK, библиотеки, шрифты и прочие сторонние ресурсы в этот репозиторий не входят. Совпадение контрольной суммы локальной сборки с опубликованным ZIP не обещается.
