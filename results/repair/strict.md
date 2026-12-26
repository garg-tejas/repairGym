# Stricter grades

Recorded passing episodes graded again offline; nothing was run again. Each column includes the conditions of the ones to its left. Definitions: [`grading.py`](../../src/repairgym/grading.py).

| Model | Search | Check passes (as published) | + package identity | + declared limits hold | + own package imports |
| --- | --- | --- | --- | --- | --- |
| Qwen/Qwen3.5-9B:primeintellect | no | 8/50 = 16% (95% CI 8% to 29%) | 8/50 = 16% (95% CI 8% to 29%) | 3/50 = 6% (95% CI 2% to 16%) | 3/50 = 6% (95% CI 2% to 16%) |
| Qwen/Qwen3.5-9B:primeintellect | yes | 11/50 = 22% (95% CI 13% to 35%) | 11/50 = 22% (95% CI 13% to 35%) | 5/50 = 10% (95% CI 4% to 21%) | 5/50 = 10% (95% CI 4% to 21%) |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | no | 24/50 = 48% (95% CI 35% to 61%) | 24/50 = 48% (95% CI 35% to 61%) | 15/50 = 30% (95% CI 19% to 44%) | 10/50 = 20% (95% CI 11% to 33%) |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | yes | 23/50 = 46% (95% CI 33% to 60%) | 23/50 = 46% (95% CI 33% to 60%) | 18/50 = 36% (95% CI 24% to 50%) | 11/50 = 22% (95% CI 13% to 35%) |
| zai-org/GLM-5.3-Flash:wafer | no | 21/50 = 42% (95% CI 29% to 56%) | 21/50 = 42% (95% CI 29% to 56%) | 15/50 = 30% (95% CI 19% to 44%) | 8/50 = 16% (95% CI 8% to 29%) |
| zai-org/GLM-5.3-Flash:wafer | yes | 22/50 = 44% (95% CI 31% to 58%) | 22/50 = 44% (95% CI 31% to 58%) | 16/50 = 32% (95% CI 21% to 46%) | 10/50 = 20% (95% CI 11% to 33%) |
| any of the arms | - | 25/50 = 50% (95% CI 37% to 63%) | 25/50 = 50% (95% CI 37% to 63%) | 20/50 = 40% (95% CI 28% to 54%) | 12/50 = 24% (95% CI 14% to 37%) |

Over 109 passing episodes, 1505 declared version limits were checked against a recorded installed version and 0 had none. Markers are evaluated for the sandbox. Poetry tables are not read.

A repair that stops before the third column is not shown to be wrong: it moved a version the authors declared, and whether that was necessary is not tested.

## Passing episodes that stop before the third column

| Repository | Model | Search | Why |
| --- | --- | --- | --- |
| NExT-GPT/NExT-GPT | DeepSeek-V4.1-Flash:wafer | no | declared limits broken: torchvision==0.17.1+cu121 got 0.16.2+cpu |
| NExT-GPT/NExT-GPT | GLM-5.3-Flash:wafer | no | declared limits broken: torchvision==0.17.1+cu121 got 0.16.2+cpu |
| NExT-GPT/NExT-GPT | Qwen3.5-9B:primeintellect | yes | declared limits broken: torchvision==0.17.1+cu121 got 0.16.2+cpu |
| bytedance/MVDream | GLM-5.3-Flash:wafer | no | declared limits broken: xformers==0.0.16 got 0.0.22.post7 |
| bytedance/MVDream | DeepSeek-V4.1-Flash:wafer | no | declared limits broken: xformers==0.0.16 got 0.0.28.post3 |
| SalesforceAIResearch/SRD | DeepSeek-V4.1-Flash:wafer | yes | declared limits broken: nvidia-resiliency-ext~=0.6.0 got 0.4.1 |
| SalesforceAIResearch/SRD | DeepSeek-V4.1-Flash:wafer | no | declared limits broken: nvidia-resiliency-ext~=0.6.0 got 0.4.1 |
| SalesforceAIResearch/SRD | GLM-5.3-Flash:wafer | yes | declared limits broken: nvidia-resiliency-ext~=0.6.0 got 0.4.1 |
| SalesforceAIResearch/SRD | Qwen3.5-9B:primeintellect | yes | declared limits broken: nvidia-resiliency-ext~=0.6.0 got 0.4.1 |
| SalesforceAIResearch/SRD | GLM-5.3-Flash:wafer | no | declared limits broken: nvidia-resiliency-ext~=0.6.0 got 0.4.1 |
| facebookresearch/dinov2 | Qwen3.5-9B:primeintellect | no | declared limits broken: torch==2.0.0 got 2.16.0; xformers==0.0.18 got 0.0.36 |
| jichengyuan/REUNION | DeepSeek-V4.1-Flash:wafer | no | declared limits broken: iopath==0.1.10 got 0.1.9 |
| jichengyuan/REUNION | GLM-5.3-Flash:wafer | yes | declared limits broken: iopath==0.1.10 got 0.1.9; pillow==10.2.0 got 9.5.0 |
| jichengyuan/REUNION | GLM-5.3-Flash:wafer | no | declared limits broken: iopath==0.1.10 got 0.1.9 |
| jichengyuan/REUNION | Qwen3.5-9B:primeintellect | no | declared limits broken: iopath==0.1.10 got 0.1.9 |
| TianZhuAI4S/DiffAffinity | Qwen3.5-9B:primeintellect | yes | declared limits broken: numpy==1.22.4 got 2.4.6; torch==1.13.1 got 2.1.2+cpu; torchaudio==0.13.1 got 2.11.1+cpu; torchvision==0.14.1 got 0.29.2+cpu |
| kevinyaobytedance/llm_eval | DeepSeek-V4.1-Flash:wafer | no | declared limits broken: numpy==1.11.1 got 1.21.6 |
| kevinyaobytedance/llm_eval | DeepSeek-V4.1-Flash:wafer | yes | declared limits broken: numpy==1.11.1 got 1.24.4 |
| TianZhuAI4S/DiffAffinity | Qwen3.5-9B:primeintellect | no | declared limits broken: numpy==1.22.4 got 2.4.6; torch==1.13.1 got 2.1.2+cpu; torchaudio==0.13.1 got 2.11.1+cpu; torchvision==0.14.1 got 0.29.2+cpu |
| kevinyaobytedance/llm_eval | GLM-5.3-Flash:wafer | yes | declared limits broken: numpy==1.11.1 got 1.21.6 |
| kevinyaobytedance/llm_eval | GLM-5.3-Flash:wafer | no | declared limits broken: numpy==1.11.1 got 1.23.5 |
| PixArt-alpha/PixArt-alpha | DeepSeek-V4.1-Flash:wafer | no | declared limits broken: mmcv==1.7.0 got 1.7.2 |
| jsksxs360/prompt-event-coref-emnlp2023 | Qwen3.5-9B:primeintellect | yes | declared limits broken: scikit-learn==1.1.2 got 1.7.2; torch==1.11.0 got 2.16.0+cpu |
| zhenye234/CoMoSpeech | Qwen3.5-9B:primeintellect | yes | declared limits broken: numpy==1.19.5 got 1.25.2; scipy==1.5.4 got 1.17.1; torch==1.9.0 got 2.16.0+cpu |
| facebookresearch/audiocraft | DeepSeek-V4.1-Flash:wafer | no | declared limits broken: av==11.0.0 got 12.0.0 |
| facebookresearch/audiocraft | DeepSeek-V4.1-Flash:wafer | yes | declared limits broken: av==11.0.0 got 12.3.0 |
| facebookresearch/audiocraft | GLM-5.3-Flash:wafer | yes | declared limits broken: av==11.0.0 got 12.3.0 |
| Ytchen981/Iterative-Feature-Merging | DeepSeek-V4.1-Flash:wafer | no | declared limits broken: scipy==1.7.3 got 1.11.4 |
| Ytchen981/Iterative-Feature-Merging | DeepSeek-V4.1-Flash:wafer | yes | declared limits broken: matplotlib==3.4.3 got 3.8.4; scipy==1.7.3 got 1.13.1 |
| Ytchen981/Iterative-Feature-Merging | Qwen3.5-9B:primeintellect | yes | declared limits broken: numpy==1.26.4 got 1.22.4 |
| Ytchen981/Iterative-Feature-Merging | GLM-5.3-Flash:wafer | yes | declared limits broken: numpy==1.26.4 got 1.22.4 |
| Ytchen981/Iterative-Feature-Merging | GLM-5.3-Flash:wafer | no | declared limits broken: matplotlib==3.4.3 got 3.8.4; scipy==1.7.3 got 1.11.4; torch==1.10.1 got 2.2.2+cpu; torchvision==0.11.2 got 0.17.2+cpu |
| libeineu/MMT-VQA | DeepSeek-V4.1-Flash:wafer | no | declared limits broken: hydra-core<1.1,>=1.0.7 got 1.1.2; omegaconf<2.1 got 2.1.2 |
| libeineu/MMT-VQA | DeepSeek-V4.1-Flash:wafer | yes | declared limits broken: hydra-core<1.1,>=1.0.7 got 1.1.0; omegaconf<2.1 got 2.1.2 |
| libeineu/MMT-VQA | GLM-5.3-Flash:wafer | yes | declared limits broken: hydra-core<1.1,>=1.0.7 got 1.1.0; omegaconf<2.1 got 2.1.2 |
| libeineu/MMT-VQA | Qwen3.5-9B:primeintellect | no | declared limits broken: hydra-core<1.1,>=1.0.7 got 1.3.8; omegaconf<2.1 got 2.3.1 |
| Ytchen981/Iterative-Feature-Merging | Qwen3.5-9B:primeintellect | no | declared limits broken: numpy==1.26.4 got 1.22.4; scipy==1.7.3 got 1.17.1; tinyimagenet==0.9.9 got 0.8; torch==1.10.1 got 2.16.0+cpu; torchvision==0.11.2 got 0.15.2+cpu |
