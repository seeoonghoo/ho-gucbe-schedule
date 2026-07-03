#!/bin/sh
set -e

SA_DIR=/var/run/secrets/kubernetes.io/serviceaccount

if [ -f "$SA_DIR/token" ]; then
  KUBE_TOKEN=$(cat "$SA_DIR/token")
  KUBE_NS=$(cat "$SA_DIR/namespace")
  kubectl config set-cluster in-cluster \
    --server=https://kubernetes.default.svc \
    --certificate-authority="$SA_DIR/ca.crt" >/dev/null
  kubectl config set-credentials in-cluster --token="$KUBE_TOKEN" >/dev/null
  kubectl config set-context in-cluster \
    --cluster=in-cluster --user=in-cluster --namespace="$KUBE_NS" >/dev/null
  kubectl config use-context in-cluster >/dev/null
fi

exec "$@"
