from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import render
from .services import (
    get_validators_status,
    get_recent_blocks,
    get_blocks_page,
    get_block_details,
)
from tmc_rpc_client import TMCClientError

def admin_required(view):
    return login_required(
        user_passes_test(
            lambda user: user.is_staff,
            login_url="/accounts/login/"
        )(view),
        login_url="/accounts/login/"
    )

@admin_required
def dashboard(request):
    validator_list = get_validators_status()

    online_count = sum(
        1 for validator in validator_list
        if validator["online"]
    )

    offline_count = len(validator_list) - online_count

    heights = [
        int(v["height"])
        for v in validator_list
        if v["online"] and v["height"] is not None
    ]

    network_height = min(heights) if heights else None

    return render(request, "administration/dashboard.html", {
        "validators": validator_list,
        "online_count": online_count,
        "offline_count": offline_count,
        "total_validators": len(validator_list),
        "network_height": network_height,
    })

@admin_required
def validators(request):
    validator_list = get_validators_status()

    online_count = sum(
        1 for validator in validator_list
        if validator["online"]
    )

    return render(request, "administration/validators.html", {
        "validators": validator_list,
        "online_count": online_count,
        "total_count": len(validator_list),
        "offline_count": len(validator_list) - online_count,
    })

@admin_required
def blocks(request):
    try:
        page = int(request.GET.get("page", 1))

        if page < 1:
            page = 1

        data = get_blocks_page(page=page, page_size=20)
        error = None

    except (ValueError, TMCClientError) as exc:
        data = {
            "blocks": [],
            "page": 1,
            "total_pages": 1,
            "total_blocks": 0,
        }
        error = str(exc)

    return render(request, "administration/blocks.html", {
        **data,
        "error": error,
    })

@admin_required
def block_detail(request, height):
    try:
        block = get_block_details(height)
        error = None

        print("BLOCK DETAIL HEIGHT:", block["height"])
        print("BLOCK DETAIL TX COUNT:", len(block["transactions"]))
        print("BLOCK DETAIL TRANSACTIONS:", block["transactions"])

    except (ValueError, TMCClientError) as exc:
        block = None
        error = str(exc)
        print("BLOCK DETAIL ERROR:", error)

    return render(request, "administration/block_detail.html", {
        "block_data": block,
        "error": error,
    })


@admin_required
def transactions(request):
    return section(request, "Tranzaksiýalar", "Tordaky tranzaksiýalaryň sanawy.")


@admin_required
def accounts(request):
    return section(request, "Ulanyjy hasaplary", "Blokçeýndäki hasaplar we balanslar.")


@admin_required
def network(request):
    return section(request, "Tor ýagdaýy", "Toruň we konsensusyň ýagdaýy.")


@admin_required
def token_management(request):
    return section(request, "Token dolandyryşy", "TMC tokeniniň çykarylyşy we umumy möçberi.")


@admin_required
def system_logs(request):
    return section(request, "Ulgam žurnaly", "Ulgamdaky wakalar we ýalňyşlyklar.")


@admin_required
def settings(request):
    return section(request, "Sazlamalar", "Administrator paneliniň sazlamalary.")


def section(request, title, description):
    return render(request, "administration/section.html", {
        "title": title,
        "description": description,
    })
