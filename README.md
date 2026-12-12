# М1-КР15-CJ: Изпълнение на граф от зависими задачи в C++ и Java

Проектът изпълнява ориентиран ацикличен граф (DAG) от зависими задачи последователно и паралелно в две среди:

- **C++17 + OpenMP tasks** със зависимости `depend` (основно чрез `depend(iterator(...))`, резервно чрез междинни join-задачи);
- **Java 17 + `CompletableFuture`** върху собствен `ExecutorService` (фиксиран пул с именувани нишки).

Освен абстрактния режим, който е основата на заданието, има **мрежов режим**. В него върховете на графа са реални операции върху синтетичен 5G пакетен трафик: парсване, филтриране, статистики по протокол, slice и клетка, GTP-U тунели, сесии, потоци, времеви прозорци, пикове и аномалии.

Подробното описание, резултатите и анализът са в `documentation.docx`. Изходният текст на документацията е в `docs/documentation.md`.

## Структура

```
cpp/            C++ изходен код, CMakeLists.txt, тестове (cpp/tests)
java/           Java изходен код (Maven), JUnit 5 тестове
config/         work.properties (правило за работа и параметри на анализа), network_weights.json
data/graphs/    CSV графовете (генерирани, не се редактират на ръка), test/ и blocks/
data/traffic/   синтетичният 5G трафик (не е в архива, генерира се)
tools/          gen_graphs.py, gen_traffic.py, calibrate_graphs.py
scripts/        build_all.sh, run_tests.sh, run_experiments.py, plot.py, compare_reports.py, package.sh, gui.py (+ gui_static/)
results/        raw/ (сурови измервания), tables/, figures/
docs/           documentation.md, изображения на графовете (docs/graphs)
```

## Зависимости

| Инструмент | Минимална версия | Бележка |
|---|---|---|
| g++ с OpenMP | GCC 9+ (за `depend(iterator)` GCC 12+) | при по-стар GCC се ползва автоматично резервният join-вариант |
| CMake | 3.16 | |
| JDK | 17 | проверено с OpenJDK 21 |
| Maven | 3.8 | изтегля JUnit 5 при първото изграждане |
| Python | 3.9+ | `pip install numpy matplotlib` |
| Graphviz | 2.40+ | командата `dot`, за изображенията на графовете |
| pandoc + XeLaTeX | по избор | само за повторно генериране на PDF |

Под Windows ползвай WSL (Ubuntu) или MSYS2. MSVC поддържа само OpenMP 2.0 и няма `task depend`.

**Windows с един клик:** `start.bat` проверява инструментите, изгражда C++ и Java, ако липсват (Java и без Maven, директно с `javac`), и отваря интерфейса. Ако MSYS2 липсва, работи само Java частта. Инсталиране на C++ инструментите в MSYS2:

```
pacman -S mingw-w64-ucrt-x86_64-clang mingw-w64-ucrt-x86_64-llvm-openmp mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja
```

Под Windows ползвай **clang++ с libomp**, не MinGW GCC. libgomp на MinGW не дава на нишката, която създава задачите (в `single`), да изпълнява задачи, затова при 2 нишки няма ускорение. `start.bat` избира clang++ автоматично.

Ubuntu/WSL:

```bash
sudo apt install g++ cmake openjdk-17-jdk maven python3-numpy python3-matplotlib graphviz
```

## Изграждане

```bash
./scripts/build_all.sh
```

Командата прави ръчно следното:

```bash
cmake -S cpp -B cpp/build -DCMAKE_BUILD_TYPE=Release
cmake --build cpp/build -j
cd java && mvn -B -DskipTests package && cd ..
```

Резултатът е `cpp/build/graph_exec`, `cpp/build/graph_tests` и `java/target/graph-exec.jar`. Флаговете за C++ са `-O2 -fopenmp` (Release). CMake проверява дали компилаторът поддържа `depend(iterator)` и ако не, изгражда само join-варианта. С `-DDAG_FORCE_JOIN=ON` се изключва и при наличие на поддръжка.

## Входни данни

Графовете са в архива. Трафикът (около 300 MB) се генерира детерминирано, с фиксиран seed:

```bash
python3 tools/gen_traffic.py
```

Ако искаш да пресъздадеш графовете от нулата:

```bash
python3 tools/gen_graphs.py
python3 tools/calibrate_graphs.py
```

`gen_graphs.py` пише абстрактните, тестовите и мрежовите графове. `calibrate_graphs.py` измерва последователните времена на мрежовите операции в C++ и записва тежестите в `config/network_weights.json`. След това генерира мрежовите графове наново. Калибрирането зависи от машината, затова в архива са оставени графовете, използвани за измерванията в документацията.

## Стартиране на един експеримент

C++:

```bash
./cpp/build/graph_exec --graph data/graphs/abstract_A.csv --mode abstract --executor omp --threads 4 --repeats 10 --warmup 3 --out results/raw/my.csv
./cpp/build/graph_exec --graph data/graphs/network_B.csv --mode network --executor seq --report report.txt
```

Java:

```bash
java -Xms3g -Xmx3g -jar java/target/graph-exec.jar --graph data/graphs/abstract_A.csv --mode abstract --executor future --threads 4 --repeats 10 --warmup 3 --out results/raw/my.csv
```

Общи параметри:

| Параметър | Значение |
|---|---|
| `--graph FILE` | CSV граф |
| `--mode abstract\|network` | абстрактна CPU работа или мрежови операции |
| `--executor` | C++: `seq`, `omp`, `omp-join`. Java: `seq`, `future`, `future-fj`, `future-blocking`, `custom-fifo`, `custom-priority` |
| `--threads P` | брой работни нишки |
| `--repeats R`, `--warmup W` | измервани и загряващи повторения |
| `--out FILE` | добавя по един ред на повторение в CSV |
| `--timeline FILE` | старт, край и нишка за всяка задача от последното повторение |
| `--report FILE` | текстов отчет за трафика (само мрежов режим) |
| `--profile FILE` | времена на задачите при последователното еталонно изпълнение |
| `--analyze FILE` | (C++) JSON с T1, T∞, критичен път, ширина по нива и граници |
| `--priority` | (C++) клауза `priority` според bottom level |
| `--fail-node ID --fail-policy fail-fast\|continue` | инжектирана повреда в задача |
| `--config FILE` | по подразбиране `config/work.properties` |

Всяко стартиране първо изпълнява графа последователно, извън измерването, за да получи еталонния контролен резултат. После проверява всяко повторение спрямо него. Проверката не влиза в измереното време. При несъвпадение програмата спира с код 2. При невалиден граф излиза с код 3 и описва проблема: цикъл (с възлите в него), самозависимост, липсващ възел, дублирано id или неположителна тежест.

## Всички експерименти и графики

```bash
python3 scripts/run_experiments.py
python3 scripts/plot.py
python3 scripts/compare_reports.py
```

По подразбиране броят нишки е 1, 2, 4, … до броя логически ядра. Може да се зададе с `--threads 1,2,4,8`. Суровите данни отиват в `results/raw/` заедно с `metadata.json`, който съдържа процесора, ядрата, ОС, компилатора, JDK и флаговете. Таблиците отиват в `results/tables/`, а графиките в `results/figures/`. `compare_reports.py` проверява, че отчетите за трафика от C++ и Java са идентични байт по байт и че всяко измерване е дало контролния резултат на собствената последователна версия.

## Графичен интерфейс

```bash
python3 scripts/gui.py
```

Командата стартира локален уеб интерфейс на http://127.0.0.1:8765 и отваря браузъра. Нужни са само Python и matplotlib, без допълнителни пакети. Под WSL отвори адреса в браузъра на Windows.

| Раздел | Какво прави |
|---|---|
| Експеримент | избираш граф, брой нишки, повторения и варианти на C++ и Java. Пуска се, после показва таблица (медиана, σ, ускорение, ефективност, теоретична граница), графики на време, ускорение и ефективност, времеви линии по нишки, изображение на графа с критичния път и отчета за трафика |
| Тестове | C++ тестове, невалидни графове, еднакъв резултат C++ ↔ Java, Java JUnit (през Maven) |
| Пълно изследване | пуска `run_experiments.py` и `plot.py` и показва всички таблици и графики |
| История | всички предишни пускания от интерфейса (`results/gui/<време>-<граф>/`) |
| Подготовка | изграждане (CMake и Maven) и генериране на трафика |

Изходът на командите се вижда на живо, а всяка задача може да бъде спряна.

## Тестове

```bash
./scripts/run_tests.sh
```

Тестовете проверяват:

- T1 и T∞ за малки ръчни графове;
- отхвърлянето на невалидни графове;
- еднаквия резултат на всички изпълнители при 1, 2, 4 и 8 нишки, по 10 пъти;
- общ контролен резултат между C++ и Java (`data/graphs/test/diamond_k1000.checksum`);
- мрежовите операции върху ръчно проверени записи;
- политиките при повреда.

## Допускания

Преподавателката не е предоставила CSV файлове и ресурс с правилото за работата. Затова **форматът на CSV и правилото тежест → работа са собствена спецификация** (описани в документацията, раздел 3):

- формат `id,name,weight,deps`, като зависимостите са разделени с `;`;
- работа: `weight × iterations_per_unit` итерации на 64-битов LCG с xorshift, започващ от `(id · 0x9E3779B97F4A7C15) XOR hash(резултатите на зависимостите)`.

Ако по-късно бъде даден официален ресурс:

- форматът се сменя в `cpp/src/graph.cpp` и `java/.../graph/GraphLoader.java`;
- правилото се сменя в `cpp/src/abstract_work.cpp` (`abstractTaskWork`) и `java/.../work/AbstractWorkload.java` (`taskWork`);
- константата е в `config/work.properties`.

Трафикът е изцяло синтетичен.

## Архив за Moodle

```bash
./scripts/package.sh
```

Създава `dist/M1-KR15-CJ.zip` с PDF документацията, изходния код, README, build и конфигурационните файлове, графовете, суровите данни, таблиците и графиките. Трафикът не влиза в архива, защото е около 300 MB. Генерира се с `tools/gen_traffic.py`.
