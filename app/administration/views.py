from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import render
from .services import get_validators_status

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
    return render(request, "administration/dashboard.html")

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
    return section(request, "Bloklar", "Bloklaryň sanawy we maglumatlary.")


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
