import numpy as np


def cosine_similarity(a, b):
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return np.dot(a, b) / (norm_a * norm_b)


def mmr_select(query_vec, candidates, lambda_param=0.5, top_k=5):
    """
    Maximal Marginal Relevance selection.

    Balances relevance to the query with diversity among selected chunks.
    lambda_param=0.5 weights relevance and diversity equally.

    candidates = [{text, vector, ...}]  (every candidate needs a "vector")

    F24: relevance is the cosine between ONE query vector (the user's question)
    and each candidate's stored vector. A candidate's Pinecone "score" is never
    used: it was computed against whichever query variant found the chunk
    (including hand-written sweep queries), so scores were not comparable.

    Returns copies of the selected candidates, in selection order, each with a
    "relevance" key (the cosine). Inputs are not mutated. retrieve.py bases
    its confidence label on the same numbers.
    """

    candidate_vecs = [c["vector"] for c in candidates]
    relevances = [float(cosine_similarity(query_vec, v)) for v in candidate_vecs]

    selected = []
    selected_indices = set()  # track by index to avoid identity comparison bugs on dicts

    # Keep the two strongest matches to the actual question. A second passage
    # can contain the precise formula while being semantically similar to the
    # first; diversity alone should not discard it (q53 in the eval set).
    seed_count = min(2, top_k, len(candidates))
    for i in sorted(range(len(candidates)), key=lambda i: relevances[i], reverse=True)[:seed_count]:
        selected_indices.add(i)
        selected.append({**candidates[i], "relevance": relevances[i]})

    while len(selected) < min(top_k, len(candidates)):
        best_score = -float("inf")
        best_idx = -1

        for i in range(len(candidates)):
            if i in selected_indices:
                continue

            # Max similarity to already-selected chunks (diversity penalty)
            diversity = 0.0
            for s in selected:
                sim = cosine_similarity(candidate_vecs[i], s["vector"])
                if sim > diversity:
                    diversity = sim

            score = lambda_param * relevances[i] - (1 - lambda_param) * diversity

            if score > best_score:
                best_score = score
                best_idx = i

        # Guard: if no valid candidate found, stop early
        if best_idx == -1:
            break

        selected_indices.add(best_idx)
        selected.append({**candidates[best_idx], "relevance": relevances[best_idx]})

    return selected
