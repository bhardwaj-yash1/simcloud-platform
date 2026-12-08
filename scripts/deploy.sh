#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="${K8S_NAMESPACE:-simcloud}"
kubectl create namespace "$NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -n "$NAMESPACE" -f k8s/configmap.yaml
kubectl apply -n "$NAMESPACE" -f k8s/deployment.yaml
kubectl apply -n "$NAMESPACE" -f k8s/service.yaml
kubectl apply -n "$NAMESPACE" -f k8s/hpa.yaml
kubectl rollout status -n "$NAMESPACE" deployment/simcloud-platform --timeout=120s
