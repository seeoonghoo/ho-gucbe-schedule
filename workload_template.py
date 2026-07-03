import yaml


def build_workload_yaml(gpu_code: str, description: str) -> str:
    """Build a workload.yaml content string for GPU cloud platform registration.

    Generates YAML content with fixed template fields (cuda, sharedMemory,
    containers) and substitutable fields (description, gpuSpecs). The container
    uses a lightweight probe image (traefik/whoami:latest) for verification.

    Args:
        gpu_code: GPU code (e.g. "023", "099") to be set in gpuSpecs.
        description: Description label (e.g. "RTX 5090-probe-2026-07-02-00")
            for the workload.

    Returns:
        YAML string serialized with safe_dump, ready to write to disk or pass
        to 'gcube workload register -f'.
    """
    data = {
        "description": description,
        "cuda": "12080",
        "sharedMemory": 1,
        "containers": [
            {
                "containerImage": "traefik/whoami:latest",
                "repo": "docker.io",
                "port": 80,
                "maxConnection": 20,
                "containerCommand": "",
                "isCredential": False,
                "containerEnvs": [],
                "userStorages": [],
            }
        ],
        "gpuSpecs": [{"gpuCode": gpu_code}],
    }
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def workload_filename(gpu_name: str) -> str:
    """Generate a safe filename for a workload YAML file.

    Replaces spaces with underscores and appends "_workload.yaml" suffix.

    Args:
        gpu_name: Human-readable GPU name (e.g. "RTX 5090", "V100").

    Returns:
        Safe filename string (e.g. "RTX_5090_workload.yaml", "V100_workload.yaml").
    """
    safe_name = gpu_name.replace(" ", "_")
    return f"{safe_name}_workload.yaml"


def write_workload_yaml(path: str, gpu_code: str, description: str) -> None:
    """Write a workload YAML file to disk.

    Calls build_workload_yaml to generate content, then writes it to the
    specified path with UTF-8 encoding.

    Args:
        path: Filesystem path where the YAML file will be written.
        gpu_code: GPU code to embed in gpuSpecs.
        description: Description label for the workload.
    """
    content = build_workload_yaml(gpu_code, description)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
