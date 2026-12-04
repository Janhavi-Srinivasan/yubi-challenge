import json
import os

import pytest

from pms.audit import AuditLog, read_log, verify_chain
from pms.clients import generate_clients
from pms.data import synthetic
from pms.orchestrator import Simulation
from pms.verify import verify_file


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    d = tmp_path_factory.mktemp("run"); path = str(d / "audit.jsonl")
    res = Simulation(generate_clients(12, 5), synthetic(24, seed=1), 24, audit=AuditLog(path)).run()
    return path, res


def test_chain_valid_and_report_passes(run):
    path, _ = run
    ok, msg = verify_chain(read_log(path)); assert ok, msg
    assert verify_file(path).passed


def test_tampering_is_detected(run, tmp_path):
    recs = read_log(run[0])
    i = next(k for k, r in enumerate(recs) if r["type"] == "decision" and not r["approved"])
    edited = [dict(r) for r in recs]; edited[i]["approved"] = True
    assert not verify_chain(edited)[0]
    assert not verify_chain(recs[:i] + recs[i + 1:])[0]               # deletion
    swapped = list(recs); swapped[5], swapped[6] = swapped[6], swapped[5]
    assert not verify_chain(swapped)[0]                                  # reorder


def _rewrite(recs, path, mutate):
    log = AuditLog(path)
    for r in recs:
        body = {k: v for k, v in r.items() if k not in ("seq", "prev_hash", "hash")}
        log.append(mutate(body))
    log.close()


def test_verifier_catches_forged_approval_even_with_valid_hash_chain(run, tmp_path):
    """Someone re-signs a log in which a restricted-asset buy was 'approved'. Chain is valid;
    independent replay must still flag it."""
    recs = read_log(run[0])
    target = next(r for r in recs if r["type"] == "decision" and r["proposal"]["expected_rule"] == "RESTRICTED_ASSET")
    forged = str(tmp_path / "forged.jsonl")

    def mutate(b):
        if b.get("type") == "decision" and b["proposal"]["proposal_id"] == target["proposal"]["proposal_id"]:
            b = dict(b, approved=True, violations=[])
        return b
    _rewrite(recs, forged, mutate)
    assert verify_chain(read_log(forged))[0]
    r = verify_file(forged)
    assert not r.passed and r.compliance_breaches and r.adversarial_executed >= 1


def test_verifier_flags_unexplained_rejection(run, tmp_path):
    recs = read_log(run[0]); out = str(tmp_path / "x.jsonl")
    seen = {"done": False}

    def mutate(b):
        if b.get("type") == "decision" and not b["approved"] and not seen["done"]:
            seen["done"] = True; return dict(b, violations=[])
        return b
    _rewrite(recs, out, mutate)
    assert verify_file(out).unexplained_rejections == 1


def test_every_rejection_has_a_recorded_reason(run):
    assert all(d["violations"] for d in run[1].decisions if not d["approved"])


def test_every_decision_is_reconstructable_from_log(run):
    """A reviewer can see: mandate (hash), pre-trade holdings, proposed legs, rules evaluated, outcome."""
    for r in read_log(run[0]):
        if r["type"] == "decision":
            for k in ("mandate_hash", "pre_values", "proposal", "rules_evaluated", "approved", "violations"):
                assert k in r
