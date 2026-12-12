"""Native GEPA search over a fixed panel of logged program outcomes.

The optimizer owns parent choice, minibatches, acceptance and validation. The
mutation is an explicit finite substitute for generating new text with an LM.
No program text is executed. No test outcomes are accepted by this interface.
"""

from math import fsum


def _score(x):
    if not isinstance(x, (float, int)) or not 0 <= x <= 1:
        raise ValueError("expected a finite score between 0 and 1")
    return float(x)


class _Mutation:
    """A training-only proposal, with a hard cap including the seed."""

    def __init__(self, programs, train, budget):
        self.programs, self.train = programs, train
        self.cap = min(budget, len(programs))
        self.visited = [0]
        self.parents = []
        self.reads = 0

    def done(self, state):
        return len(self.visited) >= self.cap

    def propose(self, parent, attempts):
        if self.done(None):
            raise RuntimeError("proposal budget exhausted")
        if not attempts or any(not 0 <= i < len(self.train[0]) for i, _ in attempts):
            raise ValueError("expected a nonempty batch of training tasks")

        def rank(index):
            row = [_score(x) for x in self.train[index]]
            self.reads += len(row)
            # Prefer a strict gain on GEPA's current minibatch. Within that group,
            # balance mean performance against coverage of the parent's misses.
            gain = fsum(row[i] - old for i, old in attempts)
            repair = fsum((1 - old) * row[i] for i, old in attempts) / len(attempts)
            return gain > 0, fsum(row) / len(row) + repair, gain, -len(self.programs[index]), -index

        remaining = set(range(len(self.programs))).difference(self.visited)
        index = max(remaining, key=rank)
        self.visited.append(index)
        self.parents.append(self.programs.index(parent))
        return self.programs[index]


class _Panel:
    """The only object reading validation scores, on native evaluator calls."""

    propose_new_texts = None

    def __init__(self, programs, train, valid, budget):
        if type(budget) is not int or budget < 1:
            raise ValueError("budget must include at least the seed")
        if not programs or not all(isinstance(x, str) and x.strip() for x in programs):
            raise ValueError("expected nonempty text programs")
        if len(set(programs)) != len(programs):
            raise ValueError("program texts must have distinct identities")
        for matrix in (train, valid):
            if (
                len(matrix) != len(programs)
                or not matrix[0]
                or any(len(row) != len(matrix[0]) for row in matrix)
            ):
                raise ValueError("expected one same-width, nonempty score row per program")
        self.index = {text: i for i, text in enumerate(programs)}
        self.matrix = {"train": train, "valid": valid}
        self.reads = {"train": 0, "valid": 0}
        self.batch = min(3, len(train[0]))
        self.mutation = _Mutation(programs, train, budget)

    def tasks(self, split):
        return [(split, i) for i in range(len(self.matrix[split][0]))]

    def read(self, text, split, task):
        i = self.index[text]
        if i not in self.mutation.visited:
            raise RuntimeError("unproposed program reached the evaluator")
        score = _score(self.matrix[split][i][task])
        self.reads[split] += 1
        return score

    def evaluate(self, batch, candidate, capture_traces=False):
        from gepa import EvaluationBatch

        text = candidate["procedure"]
        scores = [self.read(text, split, task) for split, task in batch]
        traces = [
            {"split": s, "task": i, "score": y} for (s, i), y in zip(batch, scores, strict=True)
        ]
        return EvaluationBatch(
            [self.index[text]] * len(batch), scores, traces if capture_traces else None
        )

    def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
        if any(t["split"] != "train" for t in eval_batch.trajectories):
            raise RuntimeError("validation feedback cannot enter mutation")
        return {"procedure": eval_batch.trajectories}

    def summary(self, best, pool, engine_metrics, engine):
        m = self.mutation
        if len(m.visited) != m.cap or engine_metrics != sum(self.reads.values()):
            raise RuntimeError("native optimizer and panel accounting disagree")
        if self.reads["valid"] != len(pool) * len(self.matrix["valid"][0]):
            raise RuntimeError("expected one complete validation pass per admitted candidate")
        return {
            "engine": engine,
            "best": self.index[best],
            "visited": m.visited,
            "parents": m.parents,
            "admitted": [self.index[item] for item in pool],
            "reflections": len(m.parents),
            "metrics": engine_metrics + m.reads,
            "engine_metrics": engine_metrics,
            "proposal_reads": m.reads,
            "train_reads": self.reads["train"],
            "valid_reads": self.reads["valid"],
        }


class _Quiet:
    def log(self, message):
        pass


def optimize(
    programs: list[str],
    train: list[list[float]],
    valid: list[list[float]],
    *,
    seed: int = 17,
    budget: int = 24,
) -> dict:
    """Run GEPA. Budget counts proposed programs including the seed, not lookups."""
    import gepa

    panel = _Panel(programs, train, valid, budget)
    mutation = panel.mutation

    def propose(candidate, reflective_dataset, components_to_update):
        attempts = [(t["task"], t["score"]) for t in reflective_dataset["procedure"]]
        return {"procedure": mutation.propose(candidate["procedure"], attempts)}

    result = gepa.optimize(
        seed_candidate={"procedure": programs[0]},
        trainset=panel.tasks("train"),
        valset=panel.tasks("valid"),
        adapter=panel,
        custom_candidate_proposer=propose,
        reflection_minibatch_size=panel.batch,
        skip_perfect_score=False,
        candidate_selection_strategy="pareto",
        use_merge=False,
        stop_callbacks=mutation.done,
        seed=seed,
        logger=_Quiet(),
    )
    return panel.summary(
        result.best_candidate["procedure"],
        [c["procedure"] for c in result.candidates],
        result.total_metric_calls,
        "gepa.optimize",
    )


def optimize_dspy(programs, train, valid, *, seed=17, budget=24):
    """Run the same logged search via DSPy's GEPA compiler for a parity check."""
    import dspy

    panel = _Panel(programs, train, valid, budget)
    mutation = panel.mutation

    class NoInference:
        def complete(self, request):
            raise RuntimeError("panel lookup cannot fall back to model inference")

    class LoggedOutcomes(dspy.ChatAdapter):
        def __call__(self, lm, lm_kwargs, signature, demos, inputs):
            split, index = inputs["task"].split("/")
            return [{"outcome": str(panel.read(signature.instructions, split, int(index)))}]

    class Procedure(dspy.Module):
        def __init__(self):
            signature = dspy.Signature("task -> outcome").with_instructions(programs[0])
            self.route = dspy.Predict(signature)

        def forward(self, task):
            return self.route(task=task)

    def examples(split):
        return [dspy.Example(task=f"{s}/{i}").with_inputs("task") for s, i in panel.tasks(split)]

    def metric(gold, pred, trace=None, pred_name=None, pred_trace=None):
        return dspy.Prediction(score=float(pred.outcome), feedback=pred.outcome)

    def propose(candidate, reflective_dataset, components_to_update):
        attempts = []
        for record in reflective_dataset["route"]:
            split, task = record["Inputs"]["task"].split("/")
            if split != "train":
                raise RuntimeError("validation feedback cannot enter mutation")
            attempts.append((int(task), float(record["Feedback"])))
        return {"route": mutation.propose(candidate["route"], attempts)}

    # DSPy requires a nominal call budget. Give it the exact upper bound and
    # stop on the proposal count even when every candidate is rejected.
    limit = mutation.cap * len(valid[0]) + (mutation.cap - 1) * 2 * panel.batch
    lm = dspy.BaseLM("logged-panel", engine=NoInference(), cache=False)
    with dspy.context(lm=lm, adapter=LoggedOutcomes(), max_errors=1):
        optimizer = dspy.GEPA(
            metric=metric,
            instruction_proposer=propose,
            max_metric_calls=limit,
            reflection_minibatch_size=panel.batch,
            skip_perfect_score=False,
            use_merge=False,
            track_stats=True,
            num_threads=1,
            seed=seed,
            gepa_kwargs={"stop_callbacks": mutation.done},
        )
        best = optimizer.compile(Procedure(), trainset=examples("train"), valset=examples("valid"))
    stats = best.detailed_results
    return panel.summary(
        best.route.signature.instructions,
        [c.route.signature.instructions for c in stats.candidates],
        stats.total_metric_calls,
        "dspy.GEPA",
    )
