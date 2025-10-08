#!/usr/bin/env python3
"""
Argos Orchestrator Utility
--------------------------
This tool orchestrates Argos agent lifecycle operations:
 - Install the Argos agent using Ansible
 - Fetch logs from remote servers
 - Generate .dot visualization files from fetched logs (user-defined)

Author: Okuromatsu
GitHub :
"""

import argparse
import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

# Initialize Rich console for clean CLI output
console = Console()

# -------------------- Configuration --------------------
BASE_DIR = Path(__file__).resolve().parent
ANSIBLE_DIR = BASE_DIR / "ansible-files"
DEFAULT_INVENTORY = ANSIBLE_DIR / "hosts"
PLAYBOOK_INSTALL = ANSIBLE_DIR / "install_agent-playbooks.yml"
PLAYBOOK_FETCH = ANSIBLE_DIR / "fetch_logs-playbooks.yml"
LOGS_DIR = BASE_DIR / "logs"
DEFAULT_OUTPUT_NAME = "map.dot"


# -------------------- Helper Functions --------------------
def run_playbook(playbook_path: Path, inventory_path: Path):
    """
    Executes an Ansible playbook and streams its output in real time using Rich.
    Raises subprocess.CalledProcessError if execution fails.
    """
    if not playbook_path.exists():
        console.print(f"[red]ERROR: Playbook not found:[/red] {playbook_path}")
        sys.exit(1)

    if not inventory_path.exists():
        console.print(f"[red]ERROR: Inventory file not found:[/red] {inventory_path}")
        sys.exit(1)

    console.print(f"[bold cyan]Running playbook:[/bold cyan] {playbook_path.name}")
    console.print(f"[bold blue]Inventory:[/bold blue] {inventory_path}\n")

    cmd = ["ansible-playbook", "-i", str(inventory_path), str(playbook_path)]

    with Progress(
        SpinnerColumn(), TextColumn("[progress.description]{task.description}")
    ) as progress:
        task = progress.add_task(description="Executing playbook...", total=None)
        try:
            result = subprocess.run(cmd, check=True, text=True)
            progress.update(task, description="Playbook completed successfully.")
            progress.stop()
            console.print(
                f"[green]Playbook {playbook_path.name} completed successfully.[/green]\n"
            )
            return result.returncode
        except subprocess.CalledProcessError as e:
            progress.update(task, description="Playbook execution failed.")
            progress.stop()
            console.print(
                f"[bold red]ERROR: Playbook {playbook_path.name} failed with exit code {e.returncode}.[/bold red]"
            )
            sys.exit(e.returncode)


def generate_dot_from_logs(output_name: str):
    """
    Parse fetched logs and generate a .dot graph representation.
    """
    graph_data = defaultdict(set)
    output_dot = os.path.join(BASE_DIR, output_name)

    for root, dirs, files in os.walk(LOGS_DIR):
        if files == []:
            console.print(
                f"[yellow]INFO: logs/ directory is empty, exiting without creating {output_name} [/yellow]"
            )
            sys.exit(1)
        for filename in files:
            filepath = os.path.join(LOGS_DIR, filename)
            if os.path.exists(filepath):
                try:
                    with open(filepath, "r") as f:
                        packets = json.load(f)
                        for pkt in packets:
                            src = str(pkt.get("src"))
                            dst = str(pkt.get("dst"))
                            proto = pkt.get("proto")
                            src_port = pkt.get("src_port")
                            dst_port = pkt.get("dst_port")

                            if not src or not dst or not proto:
                                continue

                            # Label Format : "PROTO:PORT" (if TCP/UDP), else protocole only
                            if proto in ("ICMP", "HTTP", "HTTPS", "Zabbix"):
                                label = proto
                            else:
                                label = f"{proto}:{src_port}->{dst_port}"

                            graph_data[(src, dst)].add(label)
                except Exception as e:
                    console.print(
                        f"[bold red]ERROR: Reading file {filepath} failed : {e}[/bold red]"
                    )

    # Write dot file
    try:
        with open(output_dot, "w") as f:
            f.write("digraph infra {\n")
            f.write("  rankdir=TB;\n")
            f.write("  layout=dot;\n  splines=curve;\n")
            f.write(
                '  node [shape=oval, style=filled, fillcolor="#C0C0C0", fontname="Arial"];\n'
            )
            f.write('  edge [color="#555", fontcolor="#000", fontname="Arial"];\n')

            for (src, dst), labels in graph_data.items():
                label_str = "\\n".join(sorted(labels))
                f.write(f'  "{src}" -> "{dst}" [label="{label_str}"];\n')

            f.write("}")
    except Exception as e:
        console.print(
            f"[bold red] ERROR: Writing of {output_name} failed : {e}[/bold red]"
        )


# -------------------- Main CLI --------------------
def main():
    parser = argparse.ArgumentParser(
        description="Argos Orchestrator Utility — Manage Argos agent deployment and log collection via Ansible."
    )

    parser.add_argument(
        "action",
        choices=["install", "fetch", "generate"],
        help="Action to perform: 'install' deploys the agent, 'fetch' retrieves logs, 'generate' builds the DOT graph.",
    )

    parser.add_argument(
        "--inventory",
        "-i",
        type=str,
        required=False,
        help="Path to an alternate Ansible hosts inventory file (optional).",
    )

    parser.add_argument(
        "--output",
        "-o",
        type=str,
        required=False,
        help=f"Name for the output .dot file (optional). DEFAULT: {DEFAULT_OUTPUT_NAME}",
    )

    args = parser.parse_args()

    inventory_path = Path(args.inventory) if args.inventory else DEFAULT_INVENTORY
    output_name = args.output if args.output else DEFAULT_OUTPUT_NAME

    console.rule("[bold white]Argos Orchestrator[/bold white]")

    if args.action == "install":
        run_playbook(PLAYBOOK_INSTALL, inventory_path)

    elif args.action == "fetch":
        run_playbook(PLAYBOOK_FETCH, inventory_path)

    elif args.action == "generate":
        generate_dot_from_logs(output_name)

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
