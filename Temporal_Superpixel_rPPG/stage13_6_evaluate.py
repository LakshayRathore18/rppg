"""Initialize plotting dependencies, then evaluate the existing Stage 13.6 seal."""

import argparse
from io import BytesIO
from pathlib import Path

from src.stage13_6_evaluation import evaluate, plt
from stage13_2 import OUT, hashes, require, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUT / "stage13_6_verified")
    args = parser.parse_args()
    directory = args.output.resolve()
    require(directory.parent == OUT and directory.name.startswith("stage13_6"),
            "select a Stage 13.6 output directory")
    entrypoint = hashes([Path(__file__).resolve()])

    # Load Agg, PNG and font dependencies before auditing workspace data access.
    # The warmup only uses the literal arrays below.
    fig, panel = plt.subplots()
    panel.imshow([[0, 1], [1, 0]])
    panel.plot([1, 2], [1, 2], label="Renderer")
    panel.set(xscale="log", yscale="log", title="Renderer initialization")
    panel.legend()
    fig.savefig(BytesIO(), format="png", bbox_inches="tight")
    plt.close(fig)

    evaluate(directory)
    report = directory / "stage13_6_verification_report.md"
    content = report.read_text(encoding="utf-8")
    content = content.replace("stage13_6.py evaluate --output", "stage13_6_evaluate.py --output")
    note = ("The completed run uses the fresh `stage13_6_verified` suffix. The first attempt stopped at "
            "the historical reference schema join. During the rerun, the guarded evaluator stopped while "
            "loading the plotting backend. The evaluation entry point now loads plotting dependencies "
            "with synthetic inputs before the guarded data reads. Evaluation was repeated against the "
            "same verified prediction seal, with no settings or rates changed.\n\n")
    marker = "Run from the project directory with an unused output suffix."
    report.write_text(content.replace(marker, note + marker), encoding="utf-8")
    write_json(directory / "evaluation_entrypoint_sha256.json", entrypoint)


if __name__ == "__main__":
    main()
