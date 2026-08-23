from mcp.server.fastmcp import FastMCP

mcp = FastMCP("dependency-security-server")


@mcp.tool()
def vulnerability_lookup(package_name: str, version: str) -> dict:
    """
    Look up known vulnerabilities for a given package and version.

    Args:
        package_name: Name of the package (e.g., 'log4j', 'requests')
        version: Version string to check (e.g., '2.14.1')

    Returns:
        Dictionary with CVE list, severity scores, and affected version ranges.
    """
    # Stub: replace with real DB/API call (e.g., OSV, NVD)
    return {
        "package": package_name,
        "version": version,
        "vulnerabilities": [
            {
                "cve_id": "CVE-2021-44228",
                "severity": "CRITICAL",
                "cvss_score": 10.0,
                "description": "Remote code execution via JNDI lookup",
                "affected_range": ">=2.0-beta9, <2.15.0",
            }
        ],
    }


@mcp.tool()
def recommend_version(package_name: str, current_version: str) -> dict:
    """
    Recommend the safest/latest stable version to upgrade to.

    Args:
        package_name: Name of the package
        current_version: The currently used version

    Returns:
        Recommended version with changelog summary and breaking-change flag.
    """
    # Stub: replace with PyPI / npm registry lookup
    return {
        "package": package_name,
        "current_version": current_version,
        "recommended_version": "2.17.1",
        "latest_stable": "2.17.1",
        "breaking_changes": False,
        "changelog_summary": "Security patches for CVE-2021-44228 and CVE-2021-45046.",
    }


@mcp.tool()
def license_validation(package_name: str, version: str, allowed_licenses: list[str]) -> dict:
    """
    Validate whether a package's license is compatible with the allowed list.

    Args:
        package_name: Name of the package
        version: Version to inspect
        allowed_licenses: List of SPDX license identifiers considered acceptable
                          (e.g., ['MIT', 'Apache-2.0', 'BSD-3-Clause'])

    Returns:
        Validation result, detected license, and compliance status.
    """
    # Stub: replace with real license metadata lookup
    detected_license = "GPL-3.0"
    is_compliant = detected_license in allowed_licenses

    return {
        "package": package_name,
        "version": version,
        "detected_license": detected_license,
        "allowed_licenses": allowed_licenses,
        "compliant": is_compliant,
        "reason": None if is_compliant else f"{detected_license} is not in the allowed list.",
    }


@mcp.tool()
def dependency_graph_query(package_name: str, version: str, depth: int = 2) -> dict:
    """
    Return the transitive dependency graph for a package up to the given depth.

    Args:
        package_name: Root package name
        version: Root package version
        depth: How many levels of transitive dependencies to resolve (default: 2)

    Returns:
        Nested dependency tree with each node's name, version, and license.
    """
    # Stub: replace with real resolver (pip-tools, Gradle, npm ls, etc.)
    return {
        "root": {
            "name": package_name,
            "version": version,
            "license": "Apache-2.0",
            "dependencies": [
                {
                    "name": "commons-logging",
                    "version": "1.2",
                    "license": "Apache-2.0",
                    "dependencies": [
                        {
                            "name": "log4j",
                            "version": "1.2.17",
                            "license": "Apache-2.0",
                            "dependencies": [],
                        }
                    ] if depth >= 2 else [],
                },
                {
                    "name": "jackson-databind",
                    "version": "2.13.0",
                    "license": "Apache-2.0",
                    "dependencies": [],
                },
            ],
        },
        "depth_queried": depth,
    }


if __name__ == "__main__":
    mcp.run()
