"""Test the R geospatial packages in the image.

Run with: pytest tests/test_r_packages.py -v

The source-build test downloads from CRAN and is marked @pytest.mark.network.
Skip it offline with: pytest tests/ -m "not network"
"""

import os
import shutil
import subprocess
import tempfile

import pytest

R_GEOSPATIAL_PACKAGES = ["sf", "terra", "units", "s2", "stars", "rstac"]
CRAN_REPO = "https://cloud.r-project.org"


def _rscript(code: str, timeout: int = 300) -> subprocess.CompletedProcess:
    """Run R code with Rscript and return the completed process."""
    return subprocess.run(
        ["Rscript", "-e", code],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _assert_ok(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 0, (
        f"Rscript exited {result.returncode}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


class TestRPackages:
    """Prebuilt R geospatial packages load and share GDAL with Python."""

    def test_geospatial_packages_load(self):
        loads = "; ".join(
            f"suppressPackageStartupMessages(library({pkg}))"
            for pkg in R_GEOSPATIAL_PACKAGES
        )
        result = _rscript(loads)
        _assert_ok(result)

    def test_sf_uses_same_gdal_as_python(self):
        from osgeo import gdal

        result = _rscript('cat(sf::sf_extSoftVersion()[["GDAL"]])')
        _assert_ok(result)
        r_gdal = result.stdout.strip()
        print(f"R sf GDAL: {r_gdal}, Python GDAL: {gdal.__version__}", end=" ")
        assert r_gdal == gdal.__version__

    def test_sf_reprojects_and_terra_reads_raster(self):
        from pyproj import Transformer

        lon, lat = -0.1276, 51.5072
        expected_x, expected_y = Transformer.from_crs(
            "EPSG:4326", "EPSG:27700", always_xy=True
        ).transform(lon, lat)

        code = f"""
        suppressPackageStartupMessages({{library(sf); library(terra)}})
        pt <- st_sfc(st_point(c({lon}, {lat})), crs = 4326)
        xy <- st_coordinates(st_transform(pt, 27700))
        cat(sprintf("XY %.3f %.3f\\n", xy[1, "X"], xy[1, "Y"]))

        r <- rast(nrows = 10, ncols = 10, xmin = 0, xmax = 10, ymin = 0, ymax = 10,
                  crs = "EPSG:4326", vals = 1:100)
        path <- tempfile(fileext = ".tif")
        writeRaster(r, path)
        back <- rast(path)
        stopifnot(nrow(back) == 10, ncol(back) == 10)
        stopifnot(global(back, "sum")[1, 1] == 5050)
        cat("RASTER OK\\n")
        """
        result = _rscript(code)
        _assert_ok(result)

        xy_line = next(
            line for line in result.stdout.splitlines() if line.startswith("XY ")
        )
        x, y = (float(v) for v in xy_line.split()[1:])
        assert abs(x - expected_x) < 1.0
        assert abs(y - expected_y) < 1.0
        assert "RASTER OK" in result.stdout


class TestRSourceBuilds:
    """R packages that compile against udunits2 build from source."""

    def test_conda_build_tools_on_path_and_udunits2_present(self):
        assert shutil.which("pkg-config") == "/opt/conda/bin/pkg-config"
        assert shutil.which("cmake") == "/opt/conda/bin/cmake"
        assert os.path.exists("/opt/conda/lib/libudunits2.so")
        assert os.path.exists("/opt/conda/include/udunits2.h")

    @pytest.mark.network
    def test_units_installs_from_source(self):
        with tempfile.TemporaryDirectory() as lib:
            code = f"""
            lib <- "{lib}"
            install.packages("units", lib = lib, repos = "{CRAN_REPO}",
                             type = "source")
            stopifnot("units" %in% rownames(installed.packages(lib.loc = lib)))
            library(units, lib.loc = lib)
            """
            result = _rscript(code, timeout=1800)
            _assert_ok(result)
