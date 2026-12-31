"""The field moves, one function per kind, written from the official deprecation guide.

Each function edits the object in place and records what it did. A change marked
sure=False is a guess or a gap that a person has to settle.
"""
from copy import deepcopy
from dataclasses import dataclass

from ruamel.yaml.comments import CommentedMap, CommentedSeq

KEEP = "x-kubernetes-preserve-unknown-fields"
ANY = "x-kubernetes-int-or-string"


@dataclass
class Change:
    action: str  # "rename", "move", "remove", "add", "set", "ask" or "quiet"
    path: str
    text: str
    sure: bool = True
    line: int | None = None


class Log(list):
    def add(self, action, path, text, sure=True, at=None, key=None):
        self.append(Change(action, path, text, sure, line_of(at, key)))


def line_of(node, key=None):
    place = getattr(node, "lc", None)
    if place is None or place.line is None:
        return None
    if key is not None and place.data and key in place.data:
        return place.data[key][0] + 1
    return place.line + 1


def maps(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def sub(node, key):
    value = node.get(key) if isinstance(node, dict) else None
    return value if isinstance(value, dict) else CommentedMap()


def rename(node, old, new, value=None):
    """Swap a key for another in the same place, keeping its comments."""
    spot = list(node).index(old)
    value = node[old] if value is None else value
    comment = node.ca.items.pop(old, None) if hasattr(node, "ca") else None
    del node[old]
    if hasattr(node, "insert"):
        node.insert(spot, new, value)
    else:
        node[new] = value
    if comment is not None:
        node.ca.items[new] = comment


def put_first(node, key, value):
    if hasattr(node, "insert"):
        node.insert(0, key, value)
    else:
        node[key] = value


def made(**fields):
    return CommentedMap(fields)


# Deployment, DaemonSet, ReplicaSet, StatefulSet

def workload(obj, old, new, log):
    spec, kind = sub(obj, "spec"), obj["kind"]
    for key, owner in (("rollbackTo", "Deployment"), ("templateGeneration", "DaemonSet")):
        if key in spec and kind == owner:
            log.add("remove", f"spec.{key}", "was removed and has no replacement", at=spec, key=key)
            del spec[key]
    if spec and spec.get("selector") is None:
        labels = sub(sub(sub(spec, "template"), "metadata"), "labels")
        spec.pop("selector", None)
        if labels:
            put_first(spec, "selector", made(matchLabels=deepcopy_plain(labels)))
            log.add("add", "spec.selector", "is now required. Copied from the pod template's labels, which is what the old version assumed", at=spec)
        else:
            log.add("ask", "spec.selector", "is now required, and the pod template has no labels to copy", False, spec)
    extensions = old == "extensions/v1beta1"
    strategy = sub(spec, "strategy" if kind == "Deployment" else "updateStrategy")
    if kind == "Deployment":
        if extensions and "progressDeadlineSeconds" not in spec:
            log.add("quiet", "spec.progressDeadlineSeconds", "now defaults to 600 seconds. It used to have no limit", at=spec)
        if "revisionHistoryLimit" not in spec and old != "apps/v1beta2":
            was = "keep all" if extensions else "2"
            log.add("quiet", "spec.revisionHistoryLimit", f"now defaults to 10. It used to be {was}", at=spec)
        rolling = sub(strategy, "rollingUpdate")
        if extensions and strategy.get("type") != "Recreate":
            for key in ("maxSurge", "maxUnavailable"):
                if key not in rolling:
                    log.add("quiet", f"spec.strategy.rollingUpdate.{key}", "now defaults to 25%. It used to be 1", at=spec)
    if (kind == "DaemonSet" and extensions) or (kind == "StatefulSet" and old == "apps/v1beta1"):
        if "type" not in strategy:
            log.add("quiet", "spec.updateStrategy.type", "now defaults to RollingUpdate. It used to be OnDelete", at=spec)


def deepcopy_plain(node):
    """A copy without comments or anchors, so that they are not written twice."""
    if isinstance(node, dict):
        return CommentedMap((k, deepcopy_plain(v)) for k, v in node.items())
    if isinstance(node, list):
        return CommentedSeq(deepcopy_plain(v) for v in node)
    return node


# Ingress

def ingress_backend(node, path, log):
    if "serviceName" not in node and "servicePort" not in node:
        return
    service, spots = CommentedMap(), []
    line = node if "serviceName" in node else None
    log.add("rename", f"{path}.serviceName", "becomes service.name", at=line or node, key="serviceName")
    for key in ("serviceName", "servicePort"):
        if key in node:
            spots.append(list(node).index(key))
    if "serviceName" in node:
        service["name"] = node["serviceName"]
    if "servicePort" in node:
        port = node["servicePort"]
        text = isinstance(port, str)
        sure = not (text and port.isdigit())
        field = "name" if text and sure else "number"
        service["port"] = made(**{field: port if sure else int(port)})
        why = f"becomes service.port.{field}"
        if not sure:
            why += ". The port was a number written as text, so check that it is not a port's name"
        log.add("rename", f"{path}.servicePort", why, sure, node, "servicePort")
    for key, home, name in (("serviceName", service, "name"), ("servicePort", service.get("port"), "number")):
        if key in node:
            comment = node.ca.items.pop(key, None) if hasattr(node, "ca") else None
            if comment is not None:
                home.ca.items[name if name in home else "name"] = comment
            del node[key]
    if hasattr(node, "insert"):
        node.insert(min(spots), "service", service)
    else:
        node["service"] = service


def ingress(obj, old, new, log):
    spec = sub(obj, "spec")
    if "backend" in spec:
        log.add("rename", "spec.backend", "becomes spec.defaultBackend", at=spec, key="backend")
        rename(spec, "backend", "defaultBackend")
        ingress_backend(sub(spec, "defaultBackend"), "spec.backend", log)
    for r, rule in enumerate(maps(spec.get("rules"))):
        for p, route in enumerate(maps(sub(rule, "http").get("paths"))):
            path = f"spec.rules[{r}].http.paths[{p}]"
            ingress_backend(sub(route, "backend"), f"{path}.backend", log)
            if route.get("pathType") is None:
                route.pop("pathType", None)
                spot = list(route).index("path") + 1 if "path" in route else 0
                route.insert(spot, "pathType", "ImplementationSpecific")
                log.add("add", f"{path}.pathType", "is now required. ImplementationSpecific keeps the old behaviour", at=route)


# CustomResourceDefinition

def untyped(node, path):
    """Places in a schema that need a `type` before v1 accepts it as structural."""
    if not isinstance(node, dict):
        return
    if not node.get("type") and not node.get(ANY) and not node.get(KEEP):
        yield node, path
    for name, child in sub(node, "properties").items():
        yield from untyped(child, f"{path}.properties.{name}")
    if isinstance(node.get("items"), dict):
        yield from untyped(node["items"], f"{path}.items")
    if isinstance(node.get("additionalProperties"), dict):
        yield from untyped(node["additionalProperties"], f"{path}.additionalProperties")


def crd_schema(schema, path, log):
    for node, where in list(untyped(schema, path)):
        guess = "object" if "properties" in node or "additionalProperties" in node or where == path else "array" if "items" in node else None
        if guess:
            put_first(node, "type", guess)
            log.add("add", f"{where}.type", f"is now required. Its contents show it is {'an' if guess[0] in 'ao' else 'a'} {guess}", at=node)
        else:
            log.add("ask", f"{where}.type", "is now required, and nothing here shows which type it is", False, node)


def crd(obj, old, new, log):
    spec = sub(obj, "spec")
    if not spec.get("scope"):
        spec["scope"] = "Namespaced"
        log.add("add", "spec.scope", "must now be written out. Namespaced was the default", at=spec)
    if "version" in spec:
        name = spec["version"]
        if not spec.get("versions"):
            log.add("move", "spec.version", "becomes an entry in spec.versions", at=spec, key="version")
            rename(spec, "version", "versions", CommentedSeq([made(name=name, served=True, storage=True)]))
        else:
            log.add("remove", "spec.version", "was removed. spec.versions already lists the versions", at=spec, key="version")
            del spec["version"]
    versions = maps(spec.get("versions"))
    prune = spec.get("preserveUnknownFields")
    keeps = prune is not False
    if prune:
        log.add("move", "spec.preserveUnknownFields", f"true is no longer allowed. Becomes {KEEP} in each schema", at=spec, key="preserveUnknownFields")
        del spec["preserveUnknownFields"]
    for key, target in (("validation", "schema"), ("subresources", "subresources"), ("additionalPrinterColumns", "additionalPrinterColumns")):
        if key not in spec:
            continue
        value = spec[key]
        if value and versions:
            log.add("move", f"spec.{key}", f"moves into each entry of spec.versions as {target}", at=spec, key=key)
            for entry in versions:
                if target not in entry:
                    entry[target] = deepcopy_plain(value)
        else:
            log.add("remove", f"spec.{key}", "is empty and is not a field any more", at=spec, key=key)
        del spec[key]
    for v, entry in enumerate(versions):
        path = f"spec.versions[{v}]"
        renamed = False
        for column in maps(entry.get("additionalPrinterColumns")):
            if "JSONPath" in column:
                if not renamed:
                    log.add("rename", f"{path}.additionalPrinterColumns[*].JSONPath", "becomes jsonPath", at=column, key="JSONPath")
                rename(column, "JSONPath", "jsonPath")
                renamed = True
        schema = sub(sub(entry, "schema"), "openAPIV3Schema")
        where = f"{path}.schema.openAPIV3Schema"
        if not schema:
            entry["schema"] = made(openAPIV3Schema=CommentedMap({"type": "object", KEEP: True}))
            log.add("add", where, "is now required. This one accepts anything, as before. A real schema would be better", at=entry)
            continue
        crd_schema(schema, where, log)
        if prune and not schema.get(KEEP):
            schema[KEEP] = True
        elif keeps and not schema.get(KEEP):
            log.add("quiet", where, "now decides what is stored. Fields it does not name used to be kept and will be dropped", at=entry)
    conversion = sub(spec, "conversion")
    moved = [key for key in ("webhookClientConfig", "conversionReviewVersions") if key in conversion]
    if moved or conversion.get("strategy") == "Webhook":
        hook = conversion.setdefault("webhook", CommentedMap()) if isinstance(conversion.get("webhook"), dict) or "webhook" not in conversion else CommentedMap()
        for key in moved:
            target = "clientConfig" if key == "webhookClientConfig" else key
            log.add("move", f"spec.conversion.{key}", f"becomes spec.conversion.webhook.{target}", at=conversion, key=key)
            hook[target] = conversion.pop(key)
        if "conversionReviewVersions" not in hook:
            hook["conversionReviewVersions"] = CommentedSeq(["v1beta1"])
            log.add("add", "spec.conversion.webhook.conversionReviewVersions", "is now required. v1beta1 was the default", at=conversion)


# Webhook configurations

def webhook(obj, old, new, log):
    for w, hook in enumerate(maps(obj.get("webhooks"))):
        path = f"webhooks[{w}]"
        effects = hook.get("sideEffects")
        if effects not in ("None", "NoneOnDryRun"):
            was = f"was {effects}" if effects else "was left out"
            line = "sideEffects" if effects else None
            hook["sideEffects"] = "None"
            log.add("ask", f"{path}.sideEffects", f"{was}, and must now be None or NoneOnDryRun. None is a guess: it promises that the webhook changes nothing else", False, hook, line)
        if not hook.get("admissionReviewVersions"):
            hook["admissionReviewVersions"] = CommentedSeq(["v1beta1"])
            log.add("add", f"{path}.admissionReviewVersions", "is now required. v1beta1 was the default", at=hook)
        for key, was, now in (("failurePolicy", "Ignore", "Fail"), ("matchPolicy", "Exact", "Equivalent"), ("timeoutSeconds", "30", "10")):
            if key not in hook:
                log.add("quiet", f"{path}.{key}", f"now defaults to {now}. It used to be {was}", at=hook)


# HorizontalPodAutoscaler

def autoscaler(obj, old, new, log):
    if not old.endswith("v2beta1"):
        return
    for m, metric in enumerate(maps(sub(obj, "spec").get("metrics"))):
        kind = str(metric.get("type", ""))
        part = kind[:1].lower() + kind[1:]
        node, path = sub(metric, part), f"spec.metrics[{m}].{part}"
        if not node or not any(k.startswith("target") or k.startswith("metric") or k == "averageValue" for k in node):
            continue
        if part == "object" and "target" in node and "describedObject" not in node:
            log.add("rename", f"{path}.target", "becomes describedObject", at=node, key="target")
            rename(node, "target", "describedObject")
        target = CommentedMap()
        for key, kind_of, field in (("targetAverageUtilization", "Utilization", "averageUtilization"),
                                    ("targetAverageValue", "AverageValue", "averageValue"),
                                    ("averageValue", "AverageValue", "averageValue"),
                                    ("targetValue", "Value", "value")):
            if key in node:
                log.add("rename", f"{path}.{key}", f"becomes target.{field}, with target.type {kind_of}", at=node, key=key)
                value = node.pop(key)
                if value is not None and field not in target:
                    target.setdefault("type", kind_of)
                    target[field] = value
        name, chooser = node.get("metricName"), "metricSelector" if "metricSelector" in node else "selector"
        if "metricName" in node:
            log.add("rename", f"{path}.metricName", "becomes metric.name", at=node, key="metricName")
            inner = made(name=name)
            if chooser in node:
                log.add("move", f"{path}.{chooser}", "becomes metric.selector", at=node, key=chooser)
                inner["selector"] = node.pop(chooser)
            rename(node, "metricName", "metric", inner)
        if target:
            node["target"] = target


# Small ones

def budget(obj, old, new, log):
    spec = sub(obj, "spec")
    if "selector" in spec and spec["selector"] is not None and not any(sub(spec, "selector").values()):
        log.add("quiet", "spec.selector", "is empty. That used to match no pods and now matches every pod in the namespace", at=spec, key="selector")


def flow(obj, old, new, log):
    limited = sub(sub(obj, "spec"), "limited")
    if "assuredConcurrencyShares" in limited:
        log.add("rename", "spec.limited.assuredConcurrencyShares", "becomes nominalConcurrencyShares", at=limited, key="assuredConcurrencyShares")
        rename(limited, "assuredConcurrencyShares", "nominalConcurrencyShares")


def access(obj, old, new, log):
    spec = sub(obj, "spec")
    if "group" in spec:
        log.add("rename", "spec.group", "becomes spec.groups", at=spec, key="group")
        rename(spec, "group", "groups")


def slices(obj, old, new, log):
    for e, point in enumerate(maps(obj.get("endpoints"))):
        if "topology" not in point:
            continue
        labels, path = sub(point, "topology"), f"endpoints[{e}].topology"
        for label, field in (("kubernetes.io/hostname", "nodeName"), ("topology.kubernetes.io/zone", "zone")):
            if label in labels:
                point.setdefault(field, labels[label])
                log.add("move", f'{path}["{label}"]', f"becomes {field}", at=labels, key=label)
        rest = [k for k in labels if k not in ("kubernetes.io/hostname", "topology.kubernetes.io/zone")]
        log.add("remove", path, "cannot be written any more" + (f". These labels have no new home: {', '.join(rest)}" if rest else ""), not rest, point, "topology")
        del point["topology"]


def runtime(obj, old, new, log):
    if not old.endswith("v1alpha1") or "spec" not in obj:
        return
    spec = sub(obj, "spec")
    log.add("move", "spec", "is gone. Its fields move to the top level, and runtimeHandler becomes handler", at=obj, key="spec")
    for key, value in list(spec.items()):
        obj["handler" if key == "runtimeHandler" else key] = value
    del obj["spec"]


MOVES = {
    "Deployment": workload, "DaemonSet": workload, "ReplicaSet": workload, "StatefulSet": workload,
    "Ingress": ingress, "CustomResourceDefinition": crd,
    "MutatingWebhookConfiguration": webhook, "ValidatingWebhookConfiguration": webhook,
    "HorizontalPodAutoscaler": autoscaler, "PodDisruptionBudget": budget,
    "PriorityLevelConfiguration": flow, "EndpointSlice": slices, "RuntimeClass": runtime,
    "SubjectAccessReview": access, "LocalSubjectAccessReview": access,
}

# Which stable version each function's rules lead to. Going only part of the way
# (say, v2beta1 to v2beta2) uses the same rules, because the guide lists them so.
SAME_SHAPE = {"PodDisruptionBudget": ("policy/v1",), "PriorityLevelConfiguration": (
    "flowcontrol.apiserver.k8s.io/v1", "flowcontrol.apiserver.k8s.io/v1beta3")}


def apply(obj, new):
    old, log = obj["apiVersion"], Log()
    step = MOVES.get(obj["kind"])
    if step and new in SAME_SHAPE.get(obj["kind"], (new,)):
        step(obj, old, new, log)
    return log
