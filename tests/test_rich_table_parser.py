from rich_table_parser import parse_rich_table

GPU_LIST_OUTPUT = """
┏━━━━━━┳━━━━━━━━━━┳━━━━━━━┳━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━┓
┃ CODE ┃ GPU_NAME ┃ TIER  ┃ GPUs ┃ VRAM(GB) ┃ CPU(Core) ┃ MEM(GB) ┃ DISK(GB) ┃ PRICE/HR(₩)   ┃
┡━━━━━━╇━━━━━━━━━━╇━━━━━━━╇━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━┩
│ 014  │ V100     │ tier1 │ 1    │ 32       │ 8         │ 90      │ 200      │ 1,540 ~ 2,200 │
│ 023  │ RTX 5090 │ tier2 │ 1    │ 32       │ 12        │ 63      │ 937      │ 910 ~ 1,300   │
│ 099  │ RTX 3070 │ tier3 │ 1    │ 8        │ 12        │ 16      │ 50       │ 56 ~ 80       │
└──────┴──────────┴───────┴──────┴──────────┴───────────┴─────────┴──────────┴───────────────┘
"""


def test_parses_header_and_rows():
    rows = parse_rich_table(GPU_LIST_OUTPUT)

    assert len(rows) == 3
    assert rows[0] == {
        "CODE": "014",
        "GPU_NAME": "V100",
        "TIER": "tier1",
        "GPUs": "1",
        "VRAM(GB)": "32",
        "CPU(Core)": "8",
        "MEM(GB)": "90",
        "DISK(GB)": "200",
        "PRICE/HR(₩)": "1,540 ~ 2,200",
    }
    assert rows[1]["GPU_NAME"] == "RTX 5090"
    assert rows[1]["TIER"] == "tier2"
    assert rows[2]["GPU_NAME"] == "RTX 3070"
    assert rows[2]["TIER"] == "tier3"


def test_empty_output_returns_empty_list():
    assert parse_rich_table("") == []
    assert parse_rich_table("   \n  \n") == []
