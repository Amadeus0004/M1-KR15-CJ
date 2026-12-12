| граф | вариант | нишки | медиана ms | ст. откл. ms | ускорение |
|---|---|---|---|---|---|
| abstract_A | OpenMP depend(iterator) | 16 | 45.3 | 0.6 | 7.35 |
| abstract_A | OpenMP join-задачи | 16 | 45.3 | 0.6 | 7.35 |
| abstract_A | OpenMP + priority | 16 | 45.3 | 0.4 | 7.36 |
| abstract_A | CF + FixedThreadPool | 16 | 43.9 | 0.6 | 7.57 |
| abstract_A | CF + ForkJoinPool | 16 | 43.0 | 0.2 | 7.72 |
| abstract_A | CF блокиращ join() | 16 | 44.2 | 0.7 | 7.52 |
| abstract_A | собствен FIFO | 16 | 43.3 | 0.4 | 7.67 |
| abstract_A | собствен приоритет | 16 | 43.3 | 0.4 | 7.67 |
| abstract_B | OpenMP depend(iterator) | 16 | 148.9 | 0.5 | 2.27 |
| abstract_B | OpenMP join-задачи | 16 | 146.4 | 0.4 | 2.31 |
| abstract_B | OpenMP + priority | 16 | 147.4 | 0.3 | 2.29 |
| abstract_B | CF + FixedThreadPool | 16 | 134.5 | 1.1 | 2.50 |
| abstract_B | CF + ForkJoinPool | 16 | 132.8 | 1.0 | 2.53 |
| abstract_B | CF блокиращ join() | 16 | 145.3 | 2.9 | 2.31 |
| abstract_B | собствен FIFO | 16 | 134.0 | 1.0 | 2.51 |
| abstract_B | собствен приоритет | 16 | 132.0 | 0.7 | 2.55 |
| network_A | OpenMP depend(iterator) | 16 | 341.4 | 8.4 | 2.76 |
| network_A | OpenMP join-задачи | 16 | 340.0 | 3.3 | 2.77 |
| network_A | OpenMP + priority | 16 | 339.1 | 7.0 | 2.78 |
| network_A | CF + FixedThreadPool | 16 | 420.2 | 58.6 | 3.42 |
| network_A | CF + ForkJoinPool | 16 | 452.0 | 27.4 | 3.18 |
| network_A | CF блокиращ join() | 16 | 459.4 | 17.5 | 3.13 |
| network_A | собствен FIFO | 16 | 433.1 | 26.5 | 3.32 |
| network_A | собствен приоритет | 16 | 479.8 | 22.6 | 3.00 |
| network_B | OpenMP depend(iterator) | 16 | 726.0 | 8.3 | 1.22 |
| network_B | OpenMP join-задачи | 16 | 688.0 | 18.5 | 1.29 |
| network_B | OpenMP + priority | 16 | 707.7 | 19.9 | 1.25 |
| network_B | CF + FixedThreadPool | 16 | 1013.5 | 42.3 | 1.69 |
| network_B | CF + ForkJoinPool | 16 | 992.4 | 18.3 | 1.72 |
| network_B | CF блокиращ join() | 16 | 1031.6 | 17.4 | 1.66 |
| network_B | собствен FIFO | 16 | 992.7 | 25.9 | 1.72 |
| network_B | собствен приоритет | 16 | 992.1 | 14.9 | 1.72 |
