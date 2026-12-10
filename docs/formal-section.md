# Coding as a game against nature, and what an abstraction costs

Written 2026-12-05 for the write-up, where it became the section "Why a coarser abstraction can win". It needs no new experiment. Propositions 1 to 4 are identities or short calculations, and each is checked on small cases in `harness/tests/test_formal.py`. Results that are cited and not proved here are marked as such.

## 1. The game

**Notation.** The alphabet has m = 256 symbols. A file is x_1 … x_n. The context of position t is the D bytes before it; S is the set of contexts that occur. N_s(x) counts how often x followed context s, N_s = Σ_x N_s(x), and p̂_s = N_s(·)/N_s is the empirical next-byte distribution. H is entropy in bits.

**Players and payoff.** At each step the coder announces a distribution q_t over the alphabet, which may depend on x_1 … x_{t−1}. Nature then chooses x_t. Nature is not a probability distribution: it may choose any byte, and it knows the coder's rule. The coder pays −log2 q_t(x_t) bits, which is what an arithmetic coder charges. Nature's payoff is the coder's regret against the best predictor in hindsight that uses one fixed distribution per context:

    R(q, x) = Σ_t −log2 q_t(x_t) − L*_S(x),    L*_S(x) = Σ_s N_s·H(p̂_s).

This is a two-player zero-sum extensive-form game of perfect information with n rounds. The proposal described the one-player version, in which nature draws each byte from a distribution; this is the version with an opponent.

**Its value for one table (cited).** With a single context and N symbols, the value of the game is Shtarkov's minimax regret, log2 Σ_y max_θ P_θ(y), summed over all sequences y of length N. The normalized-maximum-likelihood coder attains it, and it does so by making nature indifferent: its regret is the same on every sequence (Shtarkov 1987). The value is ((m−1)/2)·log2 N + O(1) for fixed m (Xie & Barron 2000). The test computes this equilibrium by brute force for 2 symbols and 8 steps and for 3 symbols and 5 steps, and checks that every Dirichlet coder is beaten by nature on some sequence.

## 2. An abstraction and its exact cost

An abstraction 𝒢 is a partition of the contexts; g(s) is the group of s. A coder *in* the abstraction keeps one table per group, so q_t may depend on the past only through the bytes that followed contexts of g(s_t). This is an information abstraction in the sense of the course: the coder cannot tell the contexts of a group apart. Write N_g and p̂_g for a group's pooled counts and distribution, and L*_𝒢(x) = Σ_g N_g·H(p̂_g).

**Proposition 1 (decomposition).** For every file, every abstraction and every coder in it,

    Σ_t −log2 q_t(x_t) − L*_S(x) = HL(𝒢; x) + Σ_g r_g,

where HL(𝒢; x) = L*_𝒢(x) − L*_S(x), and r_g is the regret of group g's table: the bits the coder spent on the bytes routed to g, minus N_g·H(p̂_g).

*Proof.* Add and subtract L*_𝒢(x). Each byte is coded by exactly one table, so the coder's bits are a sum over groups. ∎

**Proposition 2 (the first term).** HL(𝒢; x) = Σ_s N_s·KL(p̂_s ‖ p̂_g(s)) ≥ 0. If 𝒢′ refines 𝒢, then HL(𝒢′) ≤ HL(𝒢), and the difference is Σ_g′ N_g′·KL(p̂_g′ ‖ p̂_g(g′)), summed over the groups of 𝒢′.

*Proof.* Within one group, Σ_s N_s·KL(p̂_s ‖ p̂_g) = N_g·H(p̂_g) − Σ_s N_s·H(p̂_s), because p̂_g is the count-weighted mean of the p̂_s. Sum over groups. The refinement statement is the same identity applied to the groups of 𝒢′ inside each group of 𝒢. ∎

So the cost of an abstraction has two parts. The first is **approximation**: what the abstraction loses with the learner taken out. It is what `ctc eval` reports as `hindsight_loss_bits`, it is 0 for the identity abstraction, and it can only fall when the abstraction is refined. The second is **regret**: one regret minimizer per table, each paying to learn its distribution.

## 3. The regret term, and when a merge pays

Take the estimator the adaptive merge cost uses, q(x) = (N_g(x) + α)/(N_g + mα). Its code length for a table depends only on the final counts n; call it L_α(n) (the Dirichlet-multinomial code length), and r_α(n) = L_α(n) − N·H(p̂) its regret.

**Proposition 3 (merge cost).** For two tables with counts a and b,

    L_α(a + b) − L_α(a) − L_α(b) = [hindsight merge cost of a and b] − [r_α(a) + r_α(b) − r_α(a + b)].

The left side is the adaptive merge cost of CLAUDE.md, and the first bracket is N_g times the weighted Jensen–Shannon divergence. A merge saves bits exactly when the regret it saves is more than the approximation it adds. (Substitute L_α = N·H + r_α.)

**Proposition 4 (how the regret grows).** If a table uses u of the m symbols and the count of each used symbol grows in proportion to N, then, as N → ∞ with m fixed,

    r_α(n) = ((u − 1)/2 + (m − u)·α)·log2 N + O(1).

*Proof.* Stirling: ln Γ(z + c) = z·ln z − z + (c − 1/2)·ln z + ln√(2π) + o(1). In L_α(n)·ln 2 = ln Γ(N + mα) − Σ_x ln Γ(n_x + α) + const, the terms z·ln z − z give N·H(p̂)·ln 2, and the rest is (mα − 1/2)·ln N − (α − 1/2)·Σ_x ln n_x over the u used symbols, which is ((m − u)·α + (u − 1)/2)·ln N + O(1). ∎

Two cases matter here.

- **KT, α = 1/2:** the multiple is (m − 1)/2 = 127.5 whatever u is. That is the rate of the game's value in section 1, so KT matches the equilibrium to leading order, and it pays that worst-case rate on every table, sparse or not.
- **α = 1/256:** the multiple is (u − 1)/2 + (256 − u)/256, about (u + 1)/2 on a sparse table. On a table that uses all 256 symbols it is the same 127.5 as KT, with a larger constant.

In numbers (from the test): on the counts (200, 30, 10, 5), KT's regret is 343 bits and α = 1/256's is 41. On a table with 40 of each of the 256 symbols, KT's is 864 bits and α = 1/256's is 2,391.

Proposition 4 is asymptotic, and with m = 256 it is far off at these sizes. For one table of N = 245 bytes, as in the counts above, the leading term alone is 1,012 bits, while the exact value of the game is 298.5 bits (Kontkanen and Myllymäki's recurrence for the NML normalizer, checked against brute force in the test). So KT pays close to the equilibrium payoff on that table, and α = 1/256 pays far less.

**Two consequences.**

1. **Why coarser can beat finer, and why it fades with data.** By Proposition 3 a merge trades approximation for regret. By Proposition 4 the regret a merge can save grows like log N, while the approximation it adds, N_g times a Jensen–Shannon divergence, grows like N unless the two distributions are the same. With few bytes per context, merging contexts that differ somewhat pays. As the file grows, only contexts that are nearly identical stay worth merging. That is RQ3's pattern: gains on some of the small files and none on enwik7.
2. **The equilibrium strategy is not the best response to real files.** KT is near-minimax and α = 1/256 is not: nature can punish it, as the dense table shows. Real files do not. As the merge criterion, α = 1/256 beat α = 1/2 by 0.052 bpb at D = 5 and 0.109 at D = 4 on text (`results.md`, RQ2). A coder that plays the equilibrium of the game against an adversary gives up bits to an opponent that is not one. This weakness of KT on large alphabets of which few symbols occur is known: Hutter (2013) derives an estimator for that case whose prior mass adapts to the number of distinct symbols seen. This is a statement about the merge criterion only; see section 5.

## 4. How this relates to the course

- **Solution-quality bounds (Kroer & Sandholm 2016, 2018).** The 2016 paper bounds how exploitable an abstraction's equilibrium is in the full game by error terms that measure how much the merged information sets differ, in payoffs and in chance probabilities. The 2018 framework gives an exact decomposition of abstraction error that holds ex post, for the specific strategy chosen, and derives its bounds from that decomposition. Proposition 1 is the counterpart here: it is also exact and ex post, computed from the file that was coded. This is what the proposal meant by the loss being "exactly the extra bits spent". *(Corrected 2026-12-08: this bullet used to say that Proposition 1 differs from their results by holding with equality; their 2018 abstract states an exact ex-post decomposition.)*
- **CFR (Zinkevich et al. 2007).** CFR bounds total regret by a sum of regrets at information sets, each handled by its own regret minimizer, so the bound grows with the number of information sets. An abstraction lowers that number and adds abstraction error. Proposition 1 has the same two parts: fewer tables mean less regret to pay, and merged tables mean approximation error.
- **Abstraction pathologies (Waugh et al. 2009).** Proposition 2 says the best a coder in the abstraction can do improves with refinement. In a two-player game that holds only when the opponent is not abstracted (their Theorem 3); with both players abstracted, the equilibrium that the solver finds can get worse. The compressor has no second abstraction, so the only thing that can make a finer abstraction worse is the regret term. The game-side experiment (the report's section "A check in a game with an opponent") measures both effects in Leduc hold'em: at 8 ranks they come apart as predicted, and at 3 ranks only the pathology appears.

## 5. What is not claimed

- **The coder that produced the results is not the one analysed.** The identities are for one Dirichlet estimator per table. The model blends each table with its parent (Witten–Bell with back-off, and an escape count in shared tables), so its regret is not a function of a table's counts alone and Propositions 3 and 4 do not apply to it. The M2 calibration (`results/m2_calibration_summary.csv`) measures how well the Dirichlet cost tracks the real one.
- **There is no worst-case guarantee for a coarse abstraction.** Nature can make the contexts of any group differ, so HL can be of order n. The decomposition is computed from the file, as Kroer and Sandholm's bounds are computed from the game.
- **No new theorem.** Shtarkov's value and Xie and Barron's rate are cited. Propositions 1 to 3 are identities and Proposition 4 is Stirling's formula.

## References

- Cesa-Bianchi & Lugosi 2006, *Prediction, Learning, and Games*, chapter 9 (the log-loss game, the minimax forecaster, mixture forecasters).
- Hutter 2013, Sparse adaptive Dirichlet-multinomial-like processes, COLT, PMLR 30:432–459: https://proceedings.mlr.press/v30/Hutter13.html
- Krichevsky & Trofimov 1981, The performance of universal encoding, *IEEE Transactions on Information Theory* 27(2).
- Kroer & Sandholm 2016, Imperfect-recall abstractions with bounds in games: https://arxiv.org/abs/1409.3302
- Kroer & Sandholm 2018, A unified framework for extensive-form game abstraction with bounds, NeurIPS: https://proceedings.neurips.cc/paper/2018/file/aa942ab2bfa6ebda4840e7360ce6e7ef-Paper.pdf
- Shtarkov 1987, Universal sequential coding of single messages, *Problems of Information Transmission* 23(3).
- Waugh, Schnizlein, Bowling & Szafron 2009, Abstraction pathologies in extensive games: https://poker.cs.ualberta.ca/publications/AAMAS09-abstraction.pdf
- Xie & Barron 2000, Asymptotic minimax regret for data compression, gambling, and prediction, *IEEE Transactions on Information Theory* 46(2).
- Zinkevich, Johanson, Bowling & Piccione 2007, Regret minimization in games with incomplete information, NeurIPS.
