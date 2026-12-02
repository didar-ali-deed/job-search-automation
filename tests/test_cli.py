"""CLI argument helpers stay independent of network and database state."""
from run import _titles, build_parser


def test_cli_parses_repeated_and_comma_separated_titles():
    args = build_parser().parse_args(["--title", "Data Analyst,AI Engineer", "--title", "MIS"])
    assert _titles(args.title) == ["Data Analyst", "AI Engineer", "MIS"]


def test_cli_supports_dry_run_provider_and_limit():
    args = build_parser().parse_args([
        "--title", "Data Engineer", "--dry-run", "--source", "bing", "--limit", "5"
    ])
    assert args.dry_run is True
    assert args.source == "bing"
    assert args.limit == 5
