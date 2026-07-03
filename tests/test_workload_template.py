import yaml

import workload_template


def test_build_workload_yaml_sets_gpu_code_and_description():
    content = workload_template.build_workload_yaml("023", "RTX 5090-probe-2026-07-02-00")
    data = yaml.safe_load(content)

    assert data["description"] == "RTX 5090-probe-2026-07-02-00"
    assert data["gpuSpecs"] == [{"gpuCode": "023"}]
    assert data["cuda"] == "12080"
    assert data["sharedMemory"] == 1
    assert data["containers"][0]["containerImage"] == "traefik/whoami:latest"
    assert data["containers"][0]["repo"] == "docker.io"


def test_workload_filename_replaces_spaces():
    assert workload_template.workload_filename("RTX 5090") == "RTX_5090_workload.yaml"
    assert workload_template.workload_filename("V100") == "V100_workload.yaml"


def test_write_workload_yaml_writes_file(tmp_path):
    path = tmp_path / "out.yaml"
    workload_template.write_workload_yaml(str(path), gpu_code="099", description="desc-1")

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["gpuSpecs"] == [{"gpuCode": "099"}]
    assert data["description"] == "desc-1"
