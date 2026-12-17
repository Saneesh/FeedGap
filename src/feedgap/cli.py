"""FeedGap's command line."""

from pathlib import Path
from typing import Annotated

import typer

from feedgap.config.errors import ConfigError
from feedgap.config.settings import Settings, load_settings
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_OUT, DEFAULT_SEED, write_catalog

app = typer.Typer(no_args_is_help=True, help="Find the product facts AI shoppers can't see.")
config_app = typer.Typer(no_args_is_help=True, help="Inspect FeedGap's configuration.")
app.add_typer(config_app, name="config")
data_app = typer.Typer(no_args_is_help=True, help="Generate FeedGap's synthetic catalog.")
app.add_typer(data_app, name="data")


@config_app.command("check")
def check() -> None:
    """Show which model each role uses and whether its provider has a key. Calls no provider."""
    try:
        settings = load_settings()
    except ConfigError as error:
        typer.echo("Configuration problems:", err=True)
        for problem in error.problems:
            typer.echo(f"  - {problem}", err=True)
        raise typer.Exit(code=1) from error
    for line in describe(settings):
        typer.echo(line)


def describe(settings: Settings) -> list[str]:
    """One line per role: its name, its model and whether its provider has a key."""
    rows = [("default", settings.default_model)] + [
        (role.value, model) for role, model in settings.models.items()
    ]
    return [
        f"{name:<8} {f'{model.provider}:{model.model_id}':<40} "
        f"{'key present' if model.provider in settings.api_keys else 'key missing'}"
        for name, model in rows
    ]


@data_app.command("generate")
def generate(
    out: Annotated[Path, typer.Option(help="Folder to write the catalog to.")] = DEFAULT_OUT,
    seed: Annotated[int, typer.Option(help="Seed: the same seed gives the same catalog.")] = (
        DEFAULT_SEED
    ),
    count: Annotated[int, typer.Option(min=1, help="Number of products.")] = DEFAULT_COUNT,
) -> None:
    """Write a synthetic feed with planted problems, its answer key and spec images."""
    written = write_catalog(out=out, seed=seed, count=count)
    typer.echo(f"Feed:       {written.feed}")
    typer.echo(f"Answer key: {written.answer_key} ({written.problem_count} planted problems)")
    typer.echo(f"Images:     {written.images} ({written.image_count} images)")
