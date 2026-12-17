# Module A benchmark by regime: val tasks, mode `strict`

Mean ADE in metres (geodesic, WGS-84), with the 95% vessel-bootstrap interval. The regime is read at the last observed point before the gap. Motion: random-regime tasks only. Depth zones (m): coast [-20, 1), shelf [-100, -20), deep [-10000, -100). Groups with few vessels have wide intervals: read them as indications, not results.

## motion

| Group | Class | Tasks | Vessels | hermite | kalman_rts | linear_geodesic |
|---|---|---:|---:|---|---|---|
| avcılık | short | 176 | 28 | 64 (48-83) | 64 (48-83) | 109 (83-145) |
| avcılık | medium | 208 | 33 | 283 (226-356) | 284 (226-358) | 551 (443-681) |
| avcılık | long | 214 | 34 | 1,352 (1,179-1,546) | 1,351 (1,179-1,544) | 2,351 (2,123-2,608) |
| diğer | short | 202 | 40 | 102 (74-140) | 99 (73-135) | 141 (100-198) |
| diğer | medium | 217 | 48 | 399 (321-509) | 389 (315-489) | 519 (437-610) |
| diğer | long | 214 | 50 | 1,400 (1,186-1,695) | 1,395 (1,183-1,693) | 1,969 (1,754-2,203) |
| durma | short | 32 | 15 | 99 (69-141) | 97 (65-143) | 114 (53-207) |
| durma | medium | 21 | 13 | 608 (213-878) | 630 (212-906) | 661 (332-905) |
| durma | long | 22 | 11 | 1,102 (761-1,450) | 1,081 (747-1,425) | 1,194 (772-1,691) |
| seyir | short | 90 | 44 | 173 (126-226) | 171 (123-224) | 275 (193-367) |
| seyir | medium | 54 | 30 | 500 (345-716) | 493 (338-704) | 772 (568-1,021) |
| seyir | long | 50 | 31 | 2,585 (2,134-3,100) | 2,555 (2,114-3,053) | 3,406 (2,715-4,050) |

## depth

| Group | Class | Tasks | Vessels | hermite | kalman_rts | linear_geodesic |
|---|---|---:|---:|---|---|---|
| coast | short | 143 | 31 | 150 (116-190) | 148 (117-184) | 201 (162-247) |
| coast | medium | 147 | 35 | 613 (451-782) | 608 (453-762) | 738 (612-886) |
| coast | long | 122 | 29 | 2,109 (1,815-2,362) | 2,090 (1,804-2,325) | 2,259 (1,992-2,565) |
| deep | short | 280 | 26 | 59 (46-77) | 58 (45-75) | 77 (58-100) |
| deep | medium | 271 | 23 | 188 (157-224) | 186 (156-222) | 372 (305-467) |
| deep | long | 287 | 25 | 1,015 (877-1,175) | 1,016 (885-1,172) | 1,824 (1,679-2,020) |
| shelf | short | 577 | 55 | 82 (70-100) | 81 (69-99) | 143 (119-176) |
| shelf | medium | 582 | 55 | 326 (281-385) | 324 (279-384) | 570 (494-653) |
| shelf | long | 591 | 55 | 1,515 (1,395-1,666) | 1,513 (1,395-1,663) | 2,488 (2,347-2,640) |

## class

| Group | Class | Tasks | Vessels | hermite | kalman_rts | linear_geodesic |
|---|---|---:|---:|---|---|---|
| Class A | short | 940 | 71 | 80 (69-93) | 80 (69-92) | 128 (109-149) |
| Class A | medium | 953 | 69 | 316 (274-375) | 314 (272-373) | 537 (477-612) |
| Class A | long | 955 | 72 | 1,432 (1,303-1,587) | 1,429 (1,300-1,581) | 2,291 (2,135-2,447) |
| Class B | short | 60 | 9 | 168 (88-262) | 158 (75-254) | 219 (86-365) |
| Class B | medium | 47 | 12 | 625 (423-824) | 622 (406-830) | 620 (402-800) |
| Class B | long | 45 | 10 | 1,695 (1,453-2,007) | 1,695 (1,445-2,012) | 1,804 (1,312-2,212) |

Code version: `eaa81a4`
