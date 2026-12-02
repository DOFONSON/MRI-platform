# НейроКонтур

Веб-платформа для дипломного проекта по анализу МРТ головного мозга и когнитивному тестированию. Требования и стек взяты из [пояснительной записки](../../text/Шаблон%20для%20XeLatex%20ядра/rpz.pdf), разделов 2.3–2.5, 2.7, 2.9 и технологической главы.

- **Клиент** загружает NIfTI, открывает срезы и результаты, выполняет задания, получает отчёты и управляет разрешениями.
- **Психолог** работает с доступными карточками клиентов, назначает задания, запускает обработку МРТ, ведёт переписку и публикует отчёты.
- **Администратор** управляет доступностью аккаунтов, наблюдает за компонентами и очередью, видит технические события.

## Архитектура

```mermaid
flowchart LR
    Browser["React · TypeScript · Niivue"] -->|HTTPS / WebSocket| Nginx
    Nginx --> API["FastAPI"]
    API --> PG[("PostgreSQL")]
    API --> S3[("MinIO")]
    PG --> Dispatch["Диспетчер"]
    Dispatch --> Redis[("Redis")]
    Redis --> Worker["Celery · инструменты МРТ"]
    Worker --> PG
    Worker --> S3
```

| Компонент | Код | Ответственность |
| --- | --- | --- |
| Интерфейс | `frontend/src` | Кабинеты, формы и карточки. Niivue загружается при открытии объёма. Когнитивные пробы выполняются в браузере. |
| REST API и события | `backend/app/main.py` и модули предметной области | Аутентификация, проверка разрешений, выдача файлов, назначения, чат и отчёты. WebSocket сообщает об изменениях, данные загружаются через REST. |
| Модель данных | `backend/app/models.py` и `backend/migrations` | Аккаунты, профили, членство, согласия, передачи, исследования, задания, результаты, отчёты и журнал. Alembic создаёт и обновляет схему. |
| Хранилище | `backend/app/storage.py` | Объекты закрыты. Исходники и артефакты имеют разные ключи. API проверяет права перед выдачей файла. |
| Диспетчер и обработчик | `backend/app/tasks.py`, `worker.py`, `methods.py` | PostgreSQL хранит статус задачи и шагов, Redis доставляет задания Celery. Обработчик захватывает задачу, продлевает аренду и сохраняет шаги отдельно. |
| Развёртывание | `compose.yaml`, `compose.prod.yaml` | Контейнеры API, хранилищ, обработчика и входного прокси. Снаружи доступен только Nginx. |

Разрешение относится к одной паре клиент — психолог. Для исследования, загруженного до начала взаимодействия, клиент явно выбирает его при передаче материалов. Задания, обработка, черновики и переписка привязаны к взаимодействию, в котором созданы. Клиент может передать выбранный результат или опубликованный отчёт. После отзыва психолог теряет доступ, клиент сохраняет свои материалы и историю. При возобновлении работы создаётся новое взаимодействие. Членство в организации используется в профиле.

Сервер хранит хеши паролей scrypt и хеши токенов сессий. Браузер получает cookie HttpOnly и SameSite. Профиль HTTPS добавляет Secure. Изменяющие запросы требуют заголовок `X-MRI-Request: 1`. Маршруты кабинетов используют hash-навигацию, состояние хранится в компонентах React. Клиентский исходник хранится в загруженном виде. Используйте обезличенные тома и имена файлов.

## Локальный запуск в Windows

Требуются Python 3.12 и Node.js 24. Все команды ниже выполняются из `platform/MRI-platform`. В этом режиме используются SQLite, закрытая локальная папка `backend/.runtime` и отдельный процесс обработчика.

**Терминал 1 — API**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
$env:MRI_DEMO_MODE = '1'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Терминал 2 — обработчик**

```powershell
cd backend
$env:MRI_DEMO_MODE = '1'
.\.venv\Scripts\python.exe -m app.cli worker
```

**Терминал 3 — веб-интерфейс**

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1
```

Откройте [локальный кабинет](http://127.0.0.1:5173). Для проверки ролей зарегистрируйте клиента и психолога в разных браузерных профилях. Клиент предоставляет доступ к МРТ, заданиям, отчётам и чату, затем загружает том. Психолог открывает карточку клиента и запускает метод «Проверка конвейера». Он сохраняет технические сведения и копию тома для проверки визуализации.

Для демонстрации статистики и отчёта предоставьте психологу доступ к категориям **МРТ и результаты** и **Отчёты**. Под психологом в карточке клиента выберите **МРТ и результаты → Создать демо-исследование**. Откроется Т1-том ON23897 со сводкой и результатами семи этапов, сохранёнными после прогона в Colab. В разделе **Отчёты → Создать отчёт** нажмите **Заполнить по демо-МРТ**. Маркировка демо сохраняется в опубликованном отчёте. Импорт готовых результатов выполняет API с `MRI_DEMO_MODE=1`. В Compose тот же параметр задаётся в `.env`.

Файл `backend/demo-data/ON23897_T1.zip` содержит снимок и результаты. Он хранится локально и подключается к API в Compose через том для чтения. Для восстановления пакета положите `MRI_FINAL_RESULTS.zip` в корень проекта, `MRI_PLATFORM_ON23897_FINAL.zip` в родительский каталог и запустите из корня проекта `python compute/prepare_demo.py`. Скрипт проверит SHA‑256 исходного T1 по сводке из Colab.

В полноэкранном редакторе отчёта нажмите **Выбрать МРТ** или **Добавить** рядом с исследованием. В открывшемся окне можно отметить целые исследования или отдельные результаты обработки. Чтобы приложить изображение, откройте в этом же окне том, выставьте нужный вид и нажмите **Прикрепить снимок к отчёту**. После нажатия **Применить выбор** в отчёте появятся отмеченные материалы и снимки. В отчёте сохраняется до 12 JPEG-снимков. Завершённые когнитивные тесты добавляются из отдельного списка. Материалы вставляются между введением и заключением по порядку добавления. Заполните отдельную интерпретацию под каждым выбранным результатом обработки МРТ и каждым когнитивным тестом. Если приложено только исходное МРТ, заполните интерпретацию снимка.

При публикации отчёт сохраняет ФИО, специализацию и организации психолога из его профиля. PDF доступен из карточки отчёта. Для установки или обновления локального API установите `requirements.txt`, примените `alembic upgrade head` и перезапустите API. В Linux для PDF нужен шрифт DejaVu Sans, в Docker он устанавливается при сборке.

Сгенерировать синтетический том и создать администратора можно из `backend`:

```powershell
.\.venv\Scripts\python.exe -m app.phantom phantom.nii.gz
.\.venv\Scripts\python.exe -m app.cli create-admin --email admin@example.test
```

Пароль администратора вводится интерактивно. Синтетический том предназначен для проверки загрузки и визуализации.

## Запуск в Docker

Нужен Linux-контейнерный движок Docker с BuildKit, Compose 2.24.4+ и доступ к соседней папке `platform/mri-processing/source/SynthSeg`. Стандартный образ вычислителя рассчитан на Linux x86-64. Контейнер MinIO собирается из [зафиксированного исходного релиза](https://github.com/minio/minio/releases/tag/RELEASE.2025-10-15T17-29-55Z). Модели SynthSeg и исходники берутся из соседней папки проекта. Если исходники получены отдельным архивом, распакуйте их в этот путь.

```powershell
Copy-Item .env.example .env
```

Заполните `.env` уникальными секретами. Для `POSTGRES_PASSWORD` используйте случайную шестнадцатеричную строку, поскольку пароль входит в URL подключения. Команда `[guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')` генерирует новое значение при каждом вызове.

```powershell
docker compose up --build -d
docker compose ps
docker compose exec api python -m app.cli create-admin --email admin@example.test
```

Локальный адрес Compose — [127.0.0.1:8080](http://127.0.0.1:8080). Для HTTPS поместите сертификат и ключ в `tls/fullchain.pem` и `tls/privkey.pem`, затем запустите `docker compose -f compose.yaml -f compose.prod.yaml up --build -d`. Этот профиль публикует TCP 80/443, перенаправляет HTTP на HTTPS и использует Secure cookie. База, брокер и хранилище остаются во внутренней сети Compose.

### Методы обработки

| Метод | Подключение |
| --- | --- |
| SynthSeg | Включён в стандартном Compose. Оригинальный CLI возвращает сегментацию и таблицу объёмов в мм³. |
| FSL BET | Выделяет мозг на исходном томе. Сохраняет `brain.nii.gz`. |
| SynthStrip | Выделяет мозг и сохраняет том и бинарную маску. Предпочтительная подготовка для NeuroFM-S при наличии обоих методов. |
| FSL FAST | Использует том BET. Возвращает вероятностные карты и объёмы ликвора, серого и белого вещества в мм³. |
| NeuroFM-S | Использует том SynthStrip. Если подключён только BET, использует его том. Сохраняет расчётный возраст мозга и объёмы. |
| FreeSurfer | Подготавливает том и регистрирует его в MNI305. Сохраняет тома с разрешением 1 и 2 мм и два тома областей для оценочных моделей. |
| MRI Visual Scores | Использует подготовленные FreeSurfer тома и сохраняет GCA, двусторонние оценки MTA и ERICA. |

Платформа автоматически добавляет подготовительный этап при выборе FAST, NeuroFM-S или MRI Visual Scores. Вычислитель переиспользует сохранённые артефакты того же исследования в рамках разрешения. Все этапы показываются по отдельности в карточке МРТ. Стандартный Compose включает SynthSeg. Все семь методов доступны после настройки полного Linux-окружения ниже.

Конвейер обрабатывает трёхмерный структурный T1w. Активный вычислитель выполняет шаги по порядку. Отзыв разрешения закрывает доступ сразу и останавливает переход к следующим шагам. При падении обработчика просроченная задача доставляется повторно, сохранённые шаги остаются доступны. Нейровизуализационные показатели и браузерные задания представляются как исследовательские данные.

### Запуск всех методов в WSL или Linux

Используйте Bash в WSL/Linux. Нужны Python 3.12 для API, Conda или Miniforge для зависимостей моделей и FreeSurfer 7.4.1. Укажите путь к своей лицензии в `FS_LICENSE`. В `average` установки FreeSurfer должны быть `mni305.cor.subfov1.mgz` и `mni305.cor.subfov2.mgz`. При отдельном расположении шаблонов задайте `MRI_MNI305_REFERENCE_DIR`. [FreeSurfer в WSL](https://surfer.nmr.mgh.harvard.edu/fswiki/FS7_wsl_ubuntu) · [Шаблоны MNI305](https://surfer.nmr.mgh.harvard.edu/fswiki/mri_surf2vol)

Из `platform/MRI-platform/backend` установите зависимости. Если у вас уже есть рабочие окружения, укажите их интерпретаторы в `models.env`.

```bash
python3.12 -m venv .venv-linux
.venv-linux/bin/python -m pip install -r requirements.txt

conda create -y -p "$HOME/.conda/envs/mri-fsl" --override-channels \
  -c https://fsl.fmrib.ox.ac.uk/fsldownloads/fslconda/public/ -c conda-forge \
  fsl-bet2 fsl-fast4

conda create -y -p "$HOME/.conda/envs/mri-synthseg" -c conda-forge python=3.8 pip
sed 's/^tensorflow-gpu==2.2.0$/tensorflow==2.2.0/' \
  ../../mri-processing/source/SynthSeg/requirements_python3.8.txt > .runtime-synthseg-requirements.txt
"$HOME/.conda/envs/mri-synthseg/bin/python" -m pip install -r .runtime-synthseg-requirements.txt

conda create -y -p "$HOME/.conda/envs/mri-neurofm" -c conda-forge python=3.10 pip
"$HOME/.conda/envs/mri-neurofm/bin/python" -m pip install \
  'git+https://github.com/rockNroll87q/NeuroFM.git@d4e3c463910d939a681d24ebdeb26d44dea6878f'

conda create -y -p "$HOME/.conda/envs/mri-torch" -c conda-forge python=3.11 pip
"$HOME/.conda/envs/mri-torch/bin/python" -m pip install torch==2.8.0 \
  --index-url https://download.pytorch.org/whl/cpu
"$HOME/.conda/envs/mri-torch/bin/python" -m pip install monai==1.5.1 nibabel==5.3.2 numpy==1.26.4 \
  'surfa @ https://github.com/freesurfer/surfa/archive/ca4e26317d3556776268ede7de20752743bf49a2.zip'

git clone https://github.com/l-kuo/mri_visual_scores_web.git "$HOME/mri_visual_scores_web"
git -C "$HOME/mri_visual_scores_web" checkout --detach aa38c810899d1485e54870b76f47675660f599c2
```

Используются расположенные рядом с платформой веса SynthSeg, SynthStrip и трёх оценочных моделей. NeuroFM загружает веса при первом использовании, поэтому обработчику нужен доступ к источнику весов либо заранее заполненный кэш. [Установка FSL через Conda](https://fsl.fmrib.ox.ac.uk/fsl/docs/install/conda.html) · [SynthStrip](https://surfer.nmr.mgh.harvard.edu/docs/synthstrip/) · [NeuroFM](https://github.com/rockNroll87q/NeuroFM/blob/main/docs/installation.md) · [Архитектура MRI Visual Scores](https://github.com/l-kuo/mri_visual_scores_web/blob/aa38c810899d1485e54870b76f47675660f599c2/src/model.py)

Один раз скопируйте `models.env.example` в `models.env` и проверьте пути. Поднимите API в первом терминале из `backend`:

```bash
source ./models.env && .venv-linux/bin/python -m alembic upgrade head &&
  .venv-linux/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Во втором терминале из той же папки:

```bash
source ./models.env && .venv-linux/bin/python -m app.cli worker
```

Из `frontend` запустите `npm run dev` и откройте кабинет. При запуске API в WSL можно запустить фронтенд в том же окружении. Профиль использует отдельное локальное хранилище `backend/.runtime-linux`. Клиент загружает обезличенный Т1-снимок, предоставляет психологу доступ, и психолог выбирает методы в карточке исследования.

При своём развёртывании задайте одинаковый `MRI_ENABLED_METHODS` для API и обработчика. Значения `MRI_<КОД>_COMMAND` в обработчике — JSON-массивы с исполняемым файлом и постоянными аргументами. `MRI_FREESURFER_COMMAND` получает исходный файл и каталог артефактов. `MRI_VISUAL_COMMAND` получает каталог артефактов FreeSurfer и путь JSON. Поддерживаются ключи `gca`, `mta_left`, `mta_right`, `erica_left`, `erica_right`. Для NeuroFM входом служит подготовленный том, выходом — JSON с `brain_age_years` и дополнительными `brain_volume_ml` и `ventricle_volume_ml`.

## Проверки и эксплуатация

Чтобы вынести вычисления на отдельную машину, используйте архив `MRI_PLATFORM_ON23897_WORKER.zip` из каталога `platform`. Веб-платформа остаётся на своём компьютере, а её обработчик передаёт стадии по SSH-туннелю с авторизацией по токену. [Развёртывание вычислителя и полный сценарий](compute/README_RU.md)

Для отдельного прогона в Google Colab используйте `MRI_PLATFORM_ON23897_COLAB.zip` и ноутбук [MRI_ON23897_COLAB.ipynb](compute/MRI_ON23897_COLAB.ipynb). Ноутбук берёт один Т1 из вашего архива и сохраняет результаты поэтапно в Google Drive с экспортом ZIP. [Инструкция для Colab](compute/COLAB_README_RU.md)

```powershell
# В backend
.\.venv\Scripts\python.exe -m pip install -r tests/requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m alembic check

# Во frontend
npm.cmd run build

# В корне платформы
docker compose -f compose.yaml -f compose.prod.yaml config --quiet
```

Задайте ежедневное резервное копирование PostgreSQL через `pg_dump -Fc` и затем резервное копирование закрытого бакета `mri-private` через `mc mirror` без удалений в отдельное закрытое хранилище. Снимок БД хранят вместе с его каталогом S3. Исходники и опубликованные артефакты используют неизменяемые ключи, так что снимок БД можно сделать первым. Для восстановления в пустой стенд остановите API, dispatcher и worker, восстановите объекты и базу через `pg_restore`, примените миграции и проверьте выдачу файлов владельцу и отказ постороннему аккаунту. Для размещения с реальными данными настройте шифрование дисков и резервных копий на стороне инфраструктуры.

Нормативы из РПЗ по 30-дневной доступности, нагрузке, времени обработки реальных МРТ и фактической точности регистрации реакции требуют отдельных измерений на целевом стенде.

