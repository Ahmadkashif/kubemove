"""One group of tests per acceptance criterion in docs/SPEC.md."""
import json

import pytest
from ruamel.yaml import YAML

from kubemove.api import load, replacement
from kubemove.check import check
from kubemove.cli import main
from kubemove.merge import merge
from kubemove.plan import read

API = load()


def fix(text, minor=32):
    items, out = read(API, text, minor)
    return items, out, [d for d in YAML(typ="safe").load_all(out)]


INGRESS = """\
# front door
apiVersion: networking.k8s.io/v1beta1
kind: Ingress
metadata:
  name: shop
spec:
  backend:
    serviceName: fallback   # keep me
    servicePort: 80
  rules:
  - host: shop.example.com
    http:
      paths:
      - path: /cart
        backend:
          serviceName: cart
          servicePort: http
"""


# 1. Which release refuses what

@pytest.mark.parametrize("version,kind,gone", [
    ("extensions/v1beta1", "Deployment", 16), ("apps/v1beta2", "StatefulSet", 16),
    ("extensions/v1beta1", "Ingress", 22), ("apiextensions.k8s.io/v1beta1", "CustomResourceDefinition", 22),
    ("batch/v1beta1", "CronJob", 25), ("policy/v1beta1", "PodSecurityPolicy", 25),
    ("autoscaling/v2beta1", "HorizontalPodAutoscaler", 25), ("autoscaling/v2beta2", "HorizontalPodAutoscaler", 26),
    ("flowcontrol.apiserver.k8s.io/v1beta3", "FlowSchema", 32), ("apps/v1", "Deployment", None), ("v1", "Pod", None)])
def test_release_that_drops_each_kind(version, kind, gone):
    assert API.removed(version, kind) == gone


def test_nothing_changes_before_the_removal():
    items, out, _ = fix(INGRESS, 21)
    assert items[0].state == "later" and items[0].gone == 22 and out == INGRESS
    assert fix(INGRESS, 22)[0][0].state == "fixed"


def test_replacement_never_steps_down_a_major_version():
    # autoscaling/v1 is stable but would lose the metrics.
    assert replacement(API, "autoscaling/v2beta1", "HorizontalPodAutoscaler", 25) == "autoscaling/v2"
    assert replacement(API, "policy/v1beta1", "PodSecurityPolicy", 25) is None


# 2. The exact fields

def test_ingress():
    items, _, (new,) = fix(INGRESS)
    assert new["apiVersion"] == "networking.k8s.io/v1"
    assert new["spec"]["defaultBackend"] == {"service": {"name": "fallback", "port": {"number": 80}}}
    route = new["spec"]["rules"][0]["http"]["paths"][0]
    assert route["backend"] == {"service": {"name": "cart", "port": {"name": "http"}}}
    assert route["pathType"] == "ImplementationSpecific"
    assert items[0].state == "fixed" and items[0].leftover == []


def test_port_number_written_as_text_is_a_question():
    items, _, (new,) = fix(INGRESS.replace("servicePort: 80", 'servicePort: "80"'))
    assert new["spec"]["defaultBackend"]["service"]["port"] == {"number": 80}
    assert items[0].state == "ask"


def test_autoscaler_every_metric_type():
    text = """\
apiVersion: autoscaling/v2beta1
kind: HorizontalPodAutoscaler
metadata: {name: web}
spec:
  maxReplicas: 5
  scaleTargetRef: {apiVersion: apps/v1, kind: Deployment, name: web}
  metrics:
  - type: Resource
    resource: {name: cpu, targetAverageUtilization: 60}
  - type: Resource
    resource: {name: memory, targetAverageValue: 200Mi}
  - type: Pods
    pods: {metricName: hits, targetAverageValue: 1k, selector: {matchLabels: {a: b}}}
  - type: Object
    object: {metricName: rps, targetValue: 10, target: {kind: Service, name: web}}
  - type: External
    external: {metricName: queue, metricSelector: {matchLabels: {q: x}}, targetAverageValue: 30}
"""
    items, _, (new,) = fix(text)
    cpu, memory, pods, thing, outside = new["spec"]["metrics"]
    assert cpu["resource"] == {"name": "cpu", "target": {"type": "Utilization", "averageUtilization": 60}}
    assert memory["resource"]["target"] == {"type": "AverageValue", "averageValue": "200Mi"}
    assert pods["pods"] == {"metric": {"name": "hits", "selector": {"matchLabels": {"a": "b"}}}, "target": {"type": "AverageValue", "averageValue": "1k"}}
    assert thing["object"] == {"metric": {"name": "rps"}, "describedObject": {"kind": "Service", "name": "web"}, "target": {"type": "Value", "value": 10}}
    assert outside["external"]["metric"]["selector"] == {"matchLabels": {"q": "x"}}
    assert items[0].state == "fixed"


CRD = """\
apiVersion: apiextensions.k8s.io/v1beta1
kind: CustomResourceDefinition
metadata: {name: cats.example.com}
spec:
  group: example.com
  names: {kind: Cat, plural: cats}
  version: v1
  versions:
  - {name: v1, served: true, storage: true}
  - {name: v2, served: true, storage: false}
  subresources: {status: {}}
  additionalPrinterColumns:
  - {name: Age, type: date, JSONPath: .metadata.creationTimestamp}
  validation:
    openAPIV3Schema:
      properties:
        spec:
          properties:
            legs: {type: integer}
            anything: {description: free}
"""


def test_custom_kind_moves_into_every_version():
    items, out, (new,) = fix(CRD)
    spec = new["spec"]
    assert spec["scope"] == "Namespaced" and not {"version", "validation", "subresources", "additionalPrinterColumns"} & set(spec)
    for entry in spec["versions"]:
        assert entry["subresources"] == {"status": {}}
        assert entry["additionalPrinterColumns"][0]["jsonPath"] == ".metadata.creationTimestamp"
        assert entry["schema"]["openAPIV3Schema"]["type"] == "object"
        assert entry["schema"]["openAPIV3Schema"]["properties"]["spec"]["type"] == "object"
    assert "&id" not in out  # copies, not YAML references
    asks = [c.path for c in items[0].changes if c.action == "ask"]
    assert len(asks) == 2 and all(path.endswith("properties.anything.type") for path in asks)


def test_custom_kind_without_a_schema_still_accepts_anything():
    text = CRD[:CRD.index("  validation:")]
    _, _, (new,) = fix(text)
    schema = new["spec"]["versions"][0]["schema"]["openAPIV3Schema"]
    assert schema == {"type": "object", "x-kubernetes-preserve-unknown-fields": True}


def test_custom_kind_conversion():
    text = CRD.replace("  version: v1\n", "  preserveUnknownFields: true\n  conversion: {strategy: Webhook, webhookClientConfig: {url: 'https://x'}}\n")
    _, _, (new,) = fix(text)
    assert new["spec"]["conversion"] == {"strategy": "Webhook", "webhook": {"clientConfig": {"url": "https://x"}, "conversionReviewVersions": ["v1beta1"]}}
    assert "preserveUnknownFields" not in new["spec"]
    assert new["spec"]["versions"][1]["schema"]["openAPIV3Schema"]["x-kubernetes-preserve-unknown-fields"] is True


def test_deployment_gets_its_selector_and_loses_rollback():
    text = """\
apiVersion: extensions/v1beta1
kind: Deployment
metadata: {name: web}
spec:
  rollbackTo: {revision: 3}
  template:
    metadata: {labels: {app: web}}
    spec: {containers: [{name: c, image: i}]}
"""
    items, _, (new,) = fix(text, 16)
    assert new["apiVersion"] == "apps/v1" and new["spec"]["selector"] == {"matchLabels": {"app": "web"}}
    assert "rollbackTo" not in new["spec"]
    quiet = {c.path for c in items[0].changes if c.action == "quiet"}
    assert "spec.revisionHistoryLimit" in quiet and "spec.progressDeadlineSeconds" in quiet


def test_webhook_side_effects_are_never_decided_silently():
    text = """\
apiVersion: admissionregistration.k8s.io/v1beta1
kind: ValidatingWebhookConfiguration
metadata: {name: w}
webhooks:
- name: a.example.com
  clientConfig: {url: 'https://x'}
"""
    items, _, (new,) = fix(text)
    assert items[0].state == "ask" and new["webhooks"][0]["admissionReviewVersions"] == ["v1beta1"]
    assert {"failurePolicy", "timeoutSeconds"} <= {c.path.split(".")[-1] for c in items[0].changes if c.action == "quiet"}


def test_empty_budget_selector_changes_meaning():
    text = "apiVersion: policy/v1beta1\nkind: PodDisruptionBudget\nmetadata: {name: b}\nspec:\n  minAvailable: 1\n  selector: {}\n"
    items, _, _ = fix(text)
    assert any(c.action == "quiet" and c.path == "spec.selector" for c in items[0].changes)


@pytest.mark.parametrize("obj", ["spec: null", "spec: 3", "spec: {rules: [null, 4, {http: null}]}", "spec: {backend: text}", "metadata: []"])
@pytest.mark.parametrize("version,kind", [("extensions/v1beta1", "Ingress"), ("extensions/v1beta1", "Deployment"), ("apiextensions.k8s.io/v1beta1", "CustomResourceDefinition"), ("autoscaling/v2beta1", "HorizontalPodAutoscaler")])
def test_odd_shapes_do_not_crash_or_pass(version, kind, obj):
    items, _, _ = fix(f"apiVersion: {version}\nkind: {kind}\n{obj}\n")
    assert items[0].refused


# 3. Nothing it cannot settle is called fixed

def test_missing_signer_is_left_to_the_person():
    text = "apiVersion: certificates.k8s.io/v1beta1\nkind: CertificateSigningRequest\nmetadata: {name: c}\nspec: {request: eA==, usages: [client auth]}\n"
    items, _, _ = fix(text)
    assert items[0].state == "ask" and [p.path for p in items[0].leftover] == ["spec.signerName"]


def test_a_kind_without_successor_is_left_alone():
    text = "apiVersion: policy/v1beta1\nkind: PodSecurityPolicy\nmetadata: {name: p}\nspec: {}\n"
    items, out, _ = fix(text)
    assert items[0].state == "stuck" and out == text


def test_templates_are_reported_not_skipped():
    for value in ("{{ .Values.name }}", "{{- include \"x\" . | nindent 4 }}"):
        items, out = read(API, f"apiVersion: extensions/v1beta1\nkind: Ingress\nmetadata:\n  name: {value}\n", 32)
        assert items[0].state == "unreadable" and "helm template" in items[0].text


def test_checker_spots_unknown_missing_and_wrong_type():
    obj = {"apiVersion": "v1", "kind": "Service", "metadata": {"name": "a", "annotations": {"x": True}}, "spec": {"prots": [], "ports": [{"name": "a", "targetPort": "web"}]}}
    found = {(p.what, p.path) for p in check(API, obj, 32)}
    assert found == {("type", "metadata.annotations.x"), ("unknown", "spec.prots"), ("missing", "spec.ports[0].port")}


# 4. The rest of the file is untouched

def test_only_changed_lines_change():
    # Odd quotes, folded text and a mixed list style would all be rewritten by a YAML library.
    extra = "---\napiVersion: v1\nkind: ConfigMap\nmetadata: {name:   odd}\ndata:\n  a:   'x'\n"
    text = INGRESS.replace("  name: shop", "  name:   \"shop\"\n  annotations:\n    note: a long text\n      over two lines\n    list: [ 1,2 ]") + extra
    items, out, _ = fix(text)
    gone = [line for line in text.splitlines() if line not in out.splitlines()]
    assert all(any(word in line for word in ("v1beta1", "backend:", "service")) for line in gone), gone
    assert out.endswith(extra) and out.startswith("# front door\n") and "# keep me" in out


def test_windows_line_endings_and_missing_last_newline():
    out = read(API, INGRESS.rstrip("\n").replace("\n", "\r\n"), 32)[1]
    assert "\n" not in out.replace("\r\n", "") and not out.endswith("\n")


def test_yaml_references_survive():
    text = INGRESS.replace("  backend:\n    serviceName", "  backend: &b\n    serviceName").replace("        backend:\n          serviceName: cart\n          servicePort: http\n", "        backend: *b\n")
    _, _, (new,) = fix(text)
    assert new["spec"]["rules"][0]["http"]["paths"][0]["backend"] == new["spec"]["defaultBackend"]


def test_objects_inside_a_list():
    body = "".join("  " + line + "\n" for line in INGRESS.splitlines()[1:])
    items, _, (new,) = fix("apiVersion: v1\nkind: List\nitems:\n- " + body.lstrip())
    assert items[0].state == "fixed" and new["items"][0]["spec"]["defaultBackend"]


def test_a_second_run_finds_nothing():
    _, out, _ = fix(INGRESS + "---\n" + CRD.replace("anything: {description: free}", "tail: {type: string}"))
    items, again = read(API, out, 32)
    assert again == out and {i.state for i in items} == {"fine"}


def test_merge_with_nearby_edits():
    old, base = "a:  1\nx\nb:  2\ny\nc:  3\n", "a: 1\nx\nb: 2\ny\nc: 3\n"
    assert merge(old, base, "a: 1\nx\nB: 2\ny\nc: 3\n") == "a:  1\nx\nB: 2\ny\nc:  3\n"
    assert merge(old, base, "a: 1\nnew\nx\nb: 2\ny\nc: 3\nd: 4\n") == "a:  1\nnew\nx\nb:  2\ny\nc:  3\nd: 4\n"
    assert merge(old, base, base) == old


def test_line_numbers_point_into_the_file():
    text = "apiVersion: v1\nkind: Pod\nmetadata: {name: a}\n---\n" + INGRESS
    items, _ = read(API, text, 32)
    lines = text.splitlines()
    for change in items[1].changes:
        if change.path.endswith(("serviceName", "servicePort", "spec.backend", "apiVersion")):
            assert change.path.split(".")[-1] in lines[change.line - 1]


# 5. Command line

def test_exit_codes_and_json(tmp_path, capsys):
    path = tmp_path / "a.yaml"
    path.write_text(INGRESS)
    assert main(["check", str(tmp_path), "--to", "1.32", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)[0]["objects"][0]["new"] == "networking.k8s.io/v1"
    assert main(["fix", str(path), "--to", "1.32"]) == 1 and path.read_text() == INGRESS
    main(["fix", str(path), "--to", "1.32", "--write"])
    capsys.readouterr()
    assert main(["check", str(path), "--to", "1.32"]) == 0
    assert "1.32 refuses 0" in capsys.readouterr().out
    assert main(["check", str(tmp_path / "none.yaml"), "--to", "1.32"]) == 2


@pytest.mark.parametrize("bad", ["1.99", "2.1", "latest", "1.3"])
def test_unknown_release_is_an_error(bad):
    with pytest.raises(SystemExit) as stop:
        main(["check", "x", "--to", bad])
    assert stop.value.code == 2
