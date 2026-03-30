# Pipeline Benchmark Results

**Date:** 2026-03-30 17:54

## Summary

### PE_SCG_MTP_2_MOCKUP_v5.xlsx

- Parse: 129.5ms (old) -> 2.7ms (cached) = **48.2x**

**Sheet: PE** (391r x 46c)

- Detection: 4442.2ms, 1 table(s) via ['gridgulp']
- Features: 132.6ms, 9200 cells
- Encoding (old): 8.1ms, 16857 tokens
- Encoding (compressed): 8.4ms, 17056 tokens = **-1% reduction**
- Encoding (sampled): 8084 tokens

**Sheet: LDPE** (382r x 46c)

- Detection: 4065.1ms, 1 table(s) via ['gridgulp']
- Features: 135.9ms, 9200 cells
- Encoding (old): 8.8ms, 17648 tokens
- Encoding (compressed): 64.7ms, 17827 tokens = **-1% reduction**
- Encoding (sampled): 8224 tokens

**Sheet: LLDPE** (390r x 46c)

- Detection: 4039.9ms, 1 table(s) via ['gridgulp']
- Features: 142.5ms, 9200 cells
- Encoding (old): 56.4ms, 16011 tokens
- Encoding (compressed): 8.9ms, 16271 tokens = **-2% reduction**
- Encoding (sampled): 7680 tokens

**Sheet: HDPE** (390r x 47c)

- Detection: 4109.6ms, 1 table(s) via ['gridgulp']
- Features: 139.2ms, 9400 cells
- Encoding (old): 9.5ms, 16199 tokens
- Encoding (compressed): 8.5ms, 16458 tokens = **-2% reduction**
- Encoding (sampled): 7673 tokens

### test_upload.xlsx

- Parse: 2.3ms (old) -> 0.1ms (cached) = **37.9x**

**Sheet: Sales** (4r x 3c)

- Detection: 25.8ms, 1 table(s) via ['gridgulp']
- Features: 0.5ms, 30 cells
- Encoding (old): 0.0ms, 47 tokens
- Encoding (compressed): 0.1ms, 62 tokens = **-32% reduction**
- Encoding (sampled): 47 tokens

**Sheet: Summary** (3r x 2c)

- Detection: 25.4ms, 1 table(s) via ['gridgulp']
- Features: 0.4ms, 20 cells
- Encoding (old): 0.0ms, 39 tokens
- Encoding (compressed): 0.1ms, 60 tokens = **-54% reduction**
- Encoding (sampled): 37 tokens
