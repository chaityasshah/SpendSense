# Data provenance

Bundled training data from [Sumeetgpt, Synthetic Indian Bank Transaction Narrations v3](https://huggingface.co/datasets/Sumeetgpt/indian-transaction-categorization-synthetic/tree/8c1257ed776f74f83871a182ac06548efd8c1308), distributed under MIT. The CSV has 970 synthetic narration/label pairs. The model keeps 675 purchase examples and maps them to 13 purchase classes. It excludes deposits, transfers and other non-purchase labels. Merchant-free context phrases in spendsense/classify.py augment training folds only. The multi-account history and small import examples are separate fictional data.

MIT License

Copyright (c) Sumeetgpt

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
