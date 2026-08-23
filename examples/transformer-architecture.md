# Transformer Architecture & LLM Layers — Step-by-Step

## Table of Contents

1. [Overview](#overview)
2. [High-Level Architecture](#high-level-architecture)
3. [Input Processing](#input-processing)
4. [Encoder Stack](#encoder-stack)
5. [Decoder Stack](#decoder-stack)
6. [Self-Attention — The Core Mechanism](#self-attention--the-core-mechanism)
7. [Multi-Head Attention](#multi-head-attention)
8. [Positional Encoding](#positional-encoding)
9. [Feed-Forward Network (FFN)](#feed-forward-network-ffn)
10. [Add & Norm (Residuals + LayerNorm / RMSNorm)](#add--norm-residuals--layernorm--rmsnorm)
11. [Final Output & Softmax](#final-output--softmax)
12. [LLM-Specific Variants](#llm-specific-variants)
13. [Training vs Inference](#training-vs-inference)
14. [Key Hyperparameters](#key-hyperparameters)
15. [Visual Summary](#visual-summary)

---

## Overview

The Transformer architecture (Vaswani et al., *"Attention Is All You Need"*, 2017) replaced recurrent models with **pure self-attention**, enabling massive parallelism and the modern LLM era. GPT, BERT, LLaMA, Claude, DeepSeek, and virtually all modern LLMs are built on this architecture.

---

## High-Level Architecture

```
                      ┌──────────────────────────┐
  "The cat sat"  ──▶  │      INPUT TOKENS        │
                      └─────────────┬────────────┘
                                    │
                      ┌─────────────▼────────────┐
                      │   TOKEN EMBEDDINGS +      │
                      │   POSITIONAL ENCODING     │
                      └─────────────┬────────────┘
                                    │
           ┌────────────────────────┼────────────────────────┐
           │              ENCODER STACK (N×)                  │
           │  ┌──────────────────────────────────────────┐    │
           │  │  Multi-Head Self-Attention → Add&Norm     │    │
           │  │  Feed-Forward Network → Add&Norm          │    │
           │  └──────────────────────────────────────────┘    │
           └────────────────────────┬────────────────────────┘
                                    │
           ┌────────────────────────┼────────────────────────┐
           │              DECODER STACK (N×)                  │
           │  ┌──────────────────────────────────────────┐    │
           │  │  Masked Multi-Head Self-Attention → A&N   │    │
           │  │  Cross-Attention (Encoder output) → A&N   │    │
           │  │  Feed-Forward Network → Add&Norm          │    │
           │  └──────────────────────────────────────────┘    │
           └────────────────────────┬────────────────────────┘
                                    │
                      ┌─────────────▼────────────┐
                      │  LINEAR + SOFTMAX → Next  │
                      │  Token Probability Dist.  │
                      └──────────────────────────┘
```

> **Note:** GPT-style (decoder-only) LLMs drop the encoder stack entirely and rely solely on the decoder with causal (masked) self-attention.

---

## Input Processing

### Step 1: Tokenization

Raw text is split into tokens using a tokenizer (BPE, WordPiece, SentencePiece, etc.).

```
"The cat sat"  →  ["The", " cat", " sat"]   (sub-word tokens)
                  →  [464, 3797, 8279]        (token IDs)
```

Common tokenizers: **GPT**: `tiktoken` (cl100k_base), **LLaMA**: SentencePiece BPE, **BERT**: WordPiece.

### Step 2: Token Embeddings

Each token ID is mapped to a dense vector via an **embedding matrix** $E \in \mathbb{R}^{V \times d_{model}}$, where:

- $V$ = vocabulary size (e.g., 50k–128k)
- $d_{model}$ = model dimension (e.g., 768 for BERT-base, 4096 for LLaMA-7B)

```
Token ID [464]  →  embedding vector [0.12, -0.34, 0.78, ..., 0.05]  (d_model dims)
```

### Step 3: Positional Encoding

Since attention is permutation-invariant (has no notion of order), **position information must be injected**:

| Method | Description | Used By |
|--------|-------------|---------|
| **Sinusoidal (absolute)** | Fixed $sin/cos$ functions per position | Original Transformer, BERT |
| **Learned (absolute)** | Trainable position embeddings | GPT-1/2 |
| **RoPE (Rotary)** | Encodes relative position via rotation matrices | LLaMA, GPT-NeoX, Qwen, DeepSeek |
| **ALiBi** | Additive linear bias to attention scores | BLOOM |

**Sinusoidal formula:**
$$PE_{(pos, 2i)} = \sin\left(\frac{pos}{10000^{2i/d_{model}}}\right)$$
$$PE_{(pos, 2i+1)} = \cos\left(\frac{pos}{10000^{2i/d_{model}}}\right)$$

---

## Self-Attention — The Core Mechanism

Self-attention lets each token "look at" every other token in the sequence to compute a context-aware representation.

### Computing Attention — Step by Step

For each token, we compute three vectors:

- **Query (Q):** "What am I looking for?"
- **Key (K):** "What do I contain?"
- **Value (V):** "What do I contribute if matched?"

$$Q = XW_Q, \quad K = XW_K, \quad V = XW_V$$

Where $X \in \mathbb{R}^{n \times d_{model}}$ is the input, and $W_Q, W_K, W_V \in \mathbb{R}^{d_{model} \times d_k}$ are learned weight matrices.

### Scaled Dot-Product Attention

$$\text{Attention}(Q, K, V) = \text{softmax}\left(\frac{QK^T}{\sqrt{d_k}}\right)V$$

**Step-by-step walkthrough:**

1. **Score computation:** $S = QK^T$ — dot product between each query and all keys → $n \times n$ matrix of raw scores.
2. **Scale:** Divide by $\sqrt{d_k}$ — prevents dot products from growing large in high dimensions, keeping softmax gradients healthy.
3. **Mask (decoder only):** Set future positions to $-\infty$ so they become 0 after softmax (causal masking).
4. **Softmax:** Convert scores to probabilities (each row sums to 1).
5. **Weighted sum:** Multiply softmax scores by $V$ → each token's output is a weighted blend of all values.

```
Q · K^T        Scale       Mask        Softmax       × V
┌──────────┐  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐
│ 0.8 0.2  │  │0.57 0.14 │ │0.57 -∞  │ │0.64 0.00 │ │   output  │
│ 0.1 0.9  │→ │0.07 0.64 │→│0.07 0.64│→│0.36 0.64│→│  vectors  │
│ 0.4 0.6  │  │0.28 0.43 │ │0.28 0.43│ │0.38 0.62│ │ n×d_v    │
└──────────┘  └──────────┘ └──────────┘ └──────────┘ └──────────┘
```

### Why $\sqrt{d_k}$?

As $d_k$ grows, the variance of the dot product grows proportionally. Without scaling, the softmax enters regions of extremely small gradients, killing learning. Dividing by $\sqrt{d_k}$ keeps variance at 1.

---

## Multi-Head Attention

Instead of one attention operation, run $h$ parallel "heads," each with smaller dimensions ($d_k = d_{model}/h$):

$$\text{MultiHead}(Q, K, V) = \text{Concat}(\text{head}_1, \ldots, \text{head}_h)W_O$$

$$\text{head}_i = \text{Attention}(QW_{Q_i}, KW_{K_i}, VW_{V_i})$$

### Why Multiple Heads?

Each head learns different relationship patterns:

| Head | Might Learn |
|------|------------|
| Head 1 | Syntactic dependencies (subject-verb) |
| Head 2 | Coreference resolution (pronouns) |
| Head 3 | Long-range semantic similarity |
| Head 4 | Positional proximity patterns |

The outputs of all heads are concatenated and projected back to $d_{model}$ via $W_O$.

---

## Encoder Stack

Each encoder layer has **two sub-layers** (repeated $N$ times):

### Sub-layer 1: Multi-Head Self-Attention

- Attends over the **entire input sequence** (bi-directional — each token sees all tokens).
- Used in BERT and encoder-decoder models (T5).

### Sub-layer 2: Feed-Forward Network (FFN)

See [Feed-Forward Network section](#feed-forward-network-ffn) below.

### Residual Connection + LayerNorm

Both sub-layers use residual connections followed by normalization:

```
output = LayerNorm(x + Sublayer(x))
```

> **BERT** uses **Post-LN** (norm after residual).  
> **LLaMA/GPT-3+** use **Pre-LN** (norm before sublayer), which stabilizes training for deep models.

---

## Decoder Stack

Each decoder layer has **three sub-layers**:

### Sub-layer 1: Masked Multi-Head Self-Attention

- **Causal masking** prevents attending to future tokens.
- During training, the entire target sequence is fed in, but mask ensures token $i$ only sees tokens $1 \ldots i$.

```
Input:  ["<s>", "The", "cat", "sat"]
Mask:   ┌────────────────────┐
        │ 1  0  0  0 │  <s> can only see <s>
        │ 1  1  0  0 │  The can see <s>, The
        │ 1  1  1  0 │  cat can see <s>, The, cat
        │ 1  1  1  1 │  sat can see all
        └────────────────────┘
```

### Sub-layer 2: Cross-Attention (Encoder-Decoder Attention)

- Queries ($Q$) come from the **decoder**, Keys and Values ($K, V$) come from the **encoder output**.
- Lets the decoder "look at" the encoded source sequence.
- **Not present in decoder-only models** (GPT, LLaMA).

### Sub-layer 3: Feed-Forward Network (FFN)

Same as encoder FFN.

---

## Positional Encoding

### RoPE (Rotary Position Embedding) — Used by most modern LLMs

RoPE encodes position by **rotating** the query and key vectors in 2D subspaces before computing attention:

$$q_m = R^d_{\Theta, m} \cdot W_q x_m$$
$$k_n = R^d_{\Theta, n} \cdot W_k x_n$$

The dot product then naturally encodes the **relative** position $(m - n)$:

$$q_m^T k_n = x_m^T W_q^T R^d_{\Theta, m-n} W_k x_n$$

This is why RoPE helps LLMs generalize to longer sequences than seen in training — the model learns relative, not absolute, position patterns.

---

## Feed-Forward Network (FFN)

The FFN is applied independently and identically to each position:

### Original Transformer

$$\text{FFN}(x) = \text{ReLU}(xW_1 + b_1)W_2 + b_2$$

A two-layer MLP with ReLU activation and an inner dimension $d_{ff}$ (typically $4 \times d_{model}$).

### Modern LLM Variants

| Variant | Formula | Used By |
|---------|---------|---------|
| **SwiGLU** | $\text{SiLU}(xW_1) \odot (xW_2) \cdot W_3$ | LLaMA, PaLM |
| **GeLU** | $x \cdot \Phi(x) \cdot W_2$ | GPT-2, BERT |
| **Gated FFN** | $(\text{SiLU}(xW_{gate}) \odot xW_{up})W_{down}$ | LLaMA 2+, Mistral |

**Why GLU variants?** Gated Linear Units (SiLU/SwiGLU) empirically outperform ReLU — they allow the network to learn *how much* of each feature to pass through rather than a hard threshold.

---

## Add & Norm (Residuals + LayerNorm / RMSNorm)

### Residual Connections

Each sub-layer's output is **added** to its input:

$$x_{out} = x_{in} + \text{Sublayer}(x_{in})$$

**Why?** Residuals allow gradients to flow directly backward, enabling training of very deep networks (100+ layers).

### Layer Normalization

Normalizes across the feature dimension for each token independently:

$$\text{LayerNorm}(x) = \gamma \cdot \frac{x - \mu}{\sqrt{\sigma^2 + \epsilon}} + \beta$$

### RMSNorm (LLaMA, Mistral, etc.)

A simplified variant that removes mean-centering (faster, similar performance):

$$\text{RMSNorm}(x) = \gamma \cdot \frac{x}{\sqrt{\frac{1}{d}\sum x_i^2 + \epsilon}}$$

### Pre-Norm vs Post-Norm

```
Post-Norm:  x → Sublayer → Norm → + → output   (Original Transformer)
                 └─────────────────┘ ↗
Pre-Norm:   x → Norm → Sublayer → + → output    (Modern LLMs)
                 └─────────────────────────┘ ↗
```

**Pre-Norm** is the de-facto standard for modern LLMs — it stabilizes training and reduces sensitivity to learning rate.

---

## Final Output & Softmax

After the final decoder layer:

1. **Linear projection:** Map from $d_{model}$ to vocabulary size $V$:
   $$z = hW_{out} + b, \quad W_{out} \in \mathbb{R}^{d_{model} \times V}$$

2. **Softmax:** Convert logits to probabilities:
   $$P(token_i) = \frac{e^{z_i}}{\sum_{j=1}^{V} e^{z_j}}$$

3. **Decoding strategy** selects the next token:

| Strategy | Description |
|----------|-------------|
| **Greedy** | Pick highest-probability token each step |
| **Temperature** | Divide logits by $T$ before softmax ($T>1$ → more diverse) |
| **Top-k** | Only consider top-k tokens, renormalize |
| **Top-p (nucleus)** | Consider the smallest set of tokens whose cumulative probability ≥ $p$ |
| **Beam search** | Keep $k$ most likely partial sequences |

---

## LLM-Specific Variants

| Model | Architecture | Norm | Activation | Position | Distinctive |
|-------|-------------|------|------------|----------|-------------|
| **GPT-3/4** | Decoder-only | Pre-LN | GeLU | Learned | Large scale, sparse MoE (GPT-4) |
| **LLaMA 1/2/3** | Decoder-only | Pre-RMSNorm | SwiGLU | RoPE | Open-source, grouped-query attention (GQA) |
| **BERT** | Encoder-only | Post-LN | GeLU | Learned | Bi-directional, MLM objective |
| **T5** | Encoder-Decoder | Pre-RMSNorm | ReLU/GEGLU | Relative bias | Text-to-text unified framework |
| **Mistral** | Decoder-only | Pre-RMSNorm | SwiGLU | RoPE | Sliding window attention, GQA |
| **DeepSeek-V2/V3** | Decoder-only | Pre-RMSNorm | SwiGLU | RoPE | Multi-head Latent Attention (MLA), MoE |
| **Claude** | Decoder-only | — | — | — | Constitutional AI, RLHF-heavy |
| **Gemma** | Decoder-only | Pre-RMSNorm | GeGLU | RoPE | GeGLU activation |

### Key Innovations in Modern LLMs

1. **Grouped-Query Attention (GQA):** Shares key/value heads across groups of query heads → reduces KV-cache memory.
2. **Multi-Query Attention (MQA):** Single KV head shared across all Q heads → extreme KV-cache reduction.
3. **Sliding Window Attention:** Each token attends only to a local window of $W$ tokens → $O(nW)$ instead of $O(n^2)$.
4. **Mixture of Experts (MoE):** Sparse FFN layers where each token is routed to top-$k$ experts → massive capacity with lower compute.

---

## Training vs Inference

### Training (Teacher Forcing)

- Full sequence fed in parallel
- Causal mask ensures no information leakage
- Loss: cross-entropy between predicted and actual next tokens
- All positions computed simultaneously → highly parallel

### Inference (Autoregressive Generation)

```
while not <eos>:
    1. Run model on current sequence
    2. Take softmax over last position's logits
    3. Sample next token (temperature, top-k, top-p)
    4. Append to sequence
    5. Cache KV states (KV-Cache) to avoid recomputation
```

### KV-Cache

The key and value tensors for all previous tokens are cached at each layer. During each new step, only the new token's Q, K, V are computed:

- Without cache: $O(n^2)$ per step
- With cache: $O(n)$ per step (only compute attention for the new token)

This is the **single most important inference optimization** in LLM serving.

---

## Key Hyperparameters

| Parameter | Typical Range | Meaning |
|-----------|--------------|---------|
| $d_{model}$ | 512 – 8192 | Hidden dimension size |
| $h$ (heads) | 8 – 128 | Number of attention heads |
| $d_k$ | $d_{model}/h$ | Dimension per head (typically 64–128) |
| $d_{ff}$ | $2\times$ – $8\times d_{model}$ | FFN inner dimension |
| $N$ (layers) | 6 – 120 | Number of encoder/decoder layers |
| $V$ (vocab) | 32k – 256k | Vocabulary size |
| Context length | 512 – 1M+ | Maximum sequence length |

---

## Visual Summary

```
┌──────────────────────────────────────────────────────────────────┐
│                     TRANSFORMER LAYER FLOW                        │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  Tokens:  [The]──────[cat]──────[sat]──────[on]──────[mat]        │
│            │           │           │           │           │        │
│            ▼           ▼           ▼           ▼           ▼        │
│         ┌───────────────────────────────────────────────────┐     │
│         │   Token Embedding + Positional Encoding (RoPE)    │     │
│         └───────────────────────┬───────────────────────────┘     │
│                                 │                                  │
│         ┌───────────────────────▼───────────────────────────┐     │
│         │             RMSNorm / LayerNorm                    │     │
│         └───────────────────────┬───────────────────────────┘     │
│                                 │                                  │
│         ┌───────────────────────▼───────────────────────────┐     │
│         │         Multi-Head Self-Attention                  │     │
│         │   Q=XWq   K=XWk   V=XWv                           │     │
│         │   scores = QK^T / √dk                              │     │
│         │   mask (if causal)                                 │     │
│         │   attn = softmax(scores) × V                       │     │
│         │   out = concat(heads) × Wo                         │     │
│         └───────────────────────┬───────────────────────────┘     │
│                                 │                                  │
│                    ┌────────────┴────────────┐                     │
│                    │    Residual +           │                     │
│                    │    x = x + attention(x) │                     │
│                    └────────────┬────────────┘                     │
│                                 │                                  │
│         ┌───────────────────────▼───────────────────────────┐     │
│         │             RMSNorm / LayerNorm                    │     │
│         └───────────────────────┬───────────────────────────┘     │
│                                 │                                  │
│         ┌───────────────────────▼───────────────────────────┐     │
│         │           Feed-Forward Network (SwiGLU)            │     │
│         │   gate = SiLU(xW_gate)                             │     │
│         │   up = xW_up                                       │     │
│         │   out = (gate ⊙ up) × W_down                      │     │
│         └───────────────────────┬───────────────────────────┘     │
│                                 │                                  │
│                    ┌────────────┴────────────┐                     │
│                    │    Residual +           │                     │
│                    │    x = x + FFN(x)       │                     │
│                    └────────────┬────────────┘                     │
│                                 │                                  │
│                    ▲            │            ▲                     │
│                    └──────── Repeat N× ───────┘                    │
│                                 │                                  │
│         ┌───────────────────────▼───────────────────────────┐     │
│         │           Final RMSNorm / LayerNorm                │     │
│         └───────────────────────┬───────────────────────────┘     │
│                                 │                                  │
│         ┌───────────────────────▼───────────────────────────┐     │
│         │      Linear (d_model → vocab_size) + Softmax       │     │
│         │      → Probability distribution over vocab          │     │
│         └───────────────────────┬───────────────────────────┘     │
│                                 │                                  │
│                           "the" (next token)                       │
│                                                                   │
└──────────────────────────────────────────────────────────────────┘
```

---

## Further Reading

- [Attention Is All You Need (Vaswani et al., 2017)](https://arxiv.org/abs/1706.03762)
- [LLaMA: Open and Efficient Foundation Language Models](https://arxiv.org/abs/2302.13971)
- [RoFormer: Enhanced Transformer with Rotary Position Embedding](https://arxiv.org/abs/2104.09864)
- [GQA: Training Generalized Multi-Query Transformer](https://arxiv.org/abs/2305.13245)
- [The Annotated Transformer (Harvard NLP)](https://nlp.seas.harvard.edu/annotated-transformer/)
- [Andrej Karpathy's "Let's build GPT from scratch"](https://www.youtube.com/watch?v=kCc8FmEb1nY)
