docker build -t ghcr.io/seeoonghoo/ho-gcube-schedule:latest .
docker push ghcr.io/seeoonghoo/ho-gcube-schedule:latest

#docker build -t docker.io/dpswpfzlzl/gcube-verifier:latest .
#docker push docker.io/dpswpfzlzl/gcube-verifier:latest

kubectl apply -f ./k8s/namespace.yaml
kubectl apply -f ./k8s/serviceaccount.yaml
kubectl apply -f ./k8s/clusterrole.yaml
kubectl apply -f ./k8s/clusterrolebinding.yaml
kubectl apply -f ./k8s/pvc.yaml


# create secret 
# notion

kubectl apply -f ./k8s/cronjob.yaml
kubectl apply -f ./k8s/nginx-configmap.yaml
kubectl apply -f ./k8s/deployment.yaml
kubectl apply -f ./k8s/service.yaml
kubectl apply -f ./k8s/gateway.yaml
kubectl apply -f ./k8s/virtualservice.yaml
