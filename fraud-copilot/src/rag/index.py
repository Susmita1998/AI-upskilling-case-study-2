"""Two separate retrieval indexes (policy, case notes) using offline TF-IDF cosine similarity.

TF-IDF is a lexical stand-in for an embedding model so the project runs offline with no
dependencies. `embed_swap_note` in the README explains how to swap in a real embedding model.
Policy is chunked by clause boundary; case notes are one chunk per note.
"""
import math
import re
from collections import Counter

from ..common import path, load_json

STOP = set("a an the and or of to in on for with is are was were be by it its as at from that this "
           "than then not no any all one over under".split())


def tokenize(text):
    toks = re.findall(r"[a-z0-9]+", text.lower())
    out = []
    for t in toks:
        if t in STOP:
            continue
        if len(t) > 3 and t.endswith("s"):
            t = t[:-1]
        out.append(t)
    return out


def chunk_policy(md):
    """Clause-boundary chunking: one chunk per '## P-xx' clause, keeping Rule AND Condition together."""
    chunks, cur = [], None
    for line in md.splitlines():
        m = re.match(r"##\s+(P-\d+)\s+(.*)", line)
        if m:
            if cur:
                chunks.append(cur)
            cur = {"id": m.group(1), "title": m.group(2).strip(), "text": ""}
        elif cur and line.strip():
            cur["text"] += line.strip() + " "
    if cur:
        chunks.append(cur)
    for c in chunks:
        c["text"] = c["text"].strip()
    return chunks


def chunk_fixed(md, size=200):
    """Fixed-length chunking, kept only to measure how often it splits a rule from its condition."""
    body = " ".join(l.strip() for l in md.splitlines() if l.strip() and not l.startswith("#"))
    return [body[i:i + size] for i in range(0, len(body), size)]


class TfidfIndex:
    def __init__(self, docs):
        self.docs = docs
        toks = [tokenize(d.get("title", "") + " " + d["text"]) for d in docs]
        df = Counter()
        for t in toks:
            df.update(set(t))
        n = len(docs)
        self.idf = {w: math.log((1 + n) / (1 + c)) + 1 for w, c in df.items()}
        self.vecs = [self._vec(t) for t in toks]

    def _vec(self, tokens):
        tf = Counter(tokens)
        v = {w: (1 + math.log(c)) * self.idf.get(w, 0.0) for w, c in tf.items() if w in self.idf}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {w: x / norm for w, x in v.items()}

    def search(self, query, top_k=3, cutoff=0.0):
        q = self._vec(tokenize(query))
        scored = []
        for d, v in zip(self.docs, self.vecs):
            s = sum(w * v.get(t, 0.0) for t, w in q.items())
            if s >= cutoff and s > 0:
                scored.append((s, d))
        scored.sort(key=lambda x: -x[0])
        return [dict(d, score=round(s, 3)) for s, d in scored[:top_k]]


class RagLayer:
    """Holds the two indexes SEPARATELY so a policy citation can never come from a case note."""

    def __init__(self, policy_md=None, notes=None, policy_cutoff=0.15, notes_cutoff=0.15):
        if policy_md is None:
            with open(path("data", "policy.md"), encoding="utf-8") as f:
                policy_md = f.read()
        if notes is None:
            notes = load_json("data", "case_notes.json")
        self.policy_cutoff, self.notes_cutoff = policy_cutoff, notes_cutoff
        self.policy = TfidfIndex(chunk_policy(policy_md))
        self.notes = TfidfIndex([dict(n, id=n["case_id"]) for n in notes])

    def search_policy(self, query, top_k):
        return [{"clause_id": r["id"], "title": r["title"], "text": r["text"], "score": r["score"]}
                for r in self.policy.search(query, top_k, self.policy_cutoff)]

    def search_notes(self, query, top_k):
        return [{"case_id": r["case_id"], "outcome": r["outcome"], "category": r["category"],
                 "text": r["text"], "score": r["score"]}
                for r in self.notes.search(query, top_k, self.notes_cutoff)]
