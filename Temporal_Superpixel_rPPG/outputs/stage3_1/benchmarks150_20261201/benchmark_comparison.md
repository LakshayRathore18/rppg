| Configuration | Flow compute s | Flow with transfers s | Pipeline s | Whole process s | FPS | GPU mean % | GPU peak % | Sampled peak VRAM MiB |
|---|---|---|---|---|---|---|---|---|
| cpu_baseline_r5_repeat1 | 43.897 | 44.092 | 204.410 | 230.256 | 0.734 | 6.099 | 50.000 | 352.000 |
| cuda_baseline_r5_repeat1 | 12.460 | 13.434 | 174.417 | 200.289 | 0.860 | 11.934 | 95.000 | 618.000 |
| cpu_propagation_r5_repeat1 | 43.895 | 44.096 | 171.346 | 201.173 | 0.875 | 8.092 | 54.000 | 379.000 |
| cuda_propagation_r5_repeat1 | 12.127 | 13.080 | 129.840 | 158.269 | 1.155 | 10.038 | 100.000 | 570.000 |
| cpu_propagation_r10_repeat1 | 42.542 | 42.739 | 162.788 | 194.073 | 0.921 | 11.659 | 82.000 | 485.000 |
| cuda_propagation_r10_repeat1 | 12.726 | 13.748 | 137.658 | 169.227 | 1.090 | 11.400 | 90.000 | 355.000 |
| cpu_propagation_r15_repeat1 | 44.032 | 44.230 | 165.311 | 189.602 | 0.907 | 2.271 | 41.000 | 331.000 |
| cuda_propagation_r15_repeat1 | 11.086 | 12.112 | 136.340 | 169.128 | 1.100 | 14.851 | 88.000 | 511.000 |

| Configuration | Retention | Median lifetime frames | Mean lifetime frames | New IDs | Retirements | Valid pixel coverage | Accepted MC IoU | SLIC refreshes |
|---|---|---|---|---|---|---|---|---|
| cpu_baseline_r5_repeat1 | 0.942 | 2.000 | 15.400 | 1309 | 1305 | 0.858 | 0.821 | 149 |
| cuda_baseline_r5_repeat1 | 0.941 | 2.000 | 15.379 | 1311 | 1307 | 0.858 | 0.821 | 149 |
| cpu_propagation_r5_repeat1 | 0.820 | 2.000 | 4.808 | 6778 | 6774 | 0.966 | 0.964 | 30 |
| cuda_propagation_r5_repeat1 | 0.820 | 2.000 | 4.792 | 6824 | 6820 | 0.966 | 0.964 | 30 |
| cpu_propagation_r10_repeat1 | 0.814 | 2.000 | 4.811 | 7653 | 7518 | 0.978 | 0.978 | 16 |
| cuda_propagation_r10_repeat1 | 0.812 | 2.000 | 4.835 | 7600 | 7596 | 0.979 | 0.977 | 15 |
| cpu_propagation_r15_repeat1 | 0.812 | 2.000 | 4.954 | 7600 | 7596 | 0.984 | 0.982 | 11 |
| cuda_propagation_r15_repeat1 | 0.814 | 2.000 | 4.964 | 7756 | 7635 | 0.986 | 0.983 | 10 |
