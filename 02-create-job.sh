kubectl create job --from=cronjob/gcube-verifier gcube-verifier-manual-test -n ho
kubectl logs -f job/gcube-verifier-manual-test -n ho
