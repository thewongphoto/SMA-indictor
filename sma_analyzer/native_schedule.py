"""Native scheduling boundary; common job/rules never depend on the OS."""
import json
from .daily_notifications import enabled_lines
from .schedule import schedule_spec,JOB_IDS,job_details


def configuration(store,provider,directory):
    regions=sorted({security.region for _,security in enabled_lines(store,provider)})
    specs={}
    jobs=list(regions)
    for identifier in JOB_IDS:
        region,phase=job_details(identifier)
        hour,minute,weekdays=schedule_spec(region,phase)
        specs[identifier]={"region":region,"phase":phase,"hour":hour,"minute":minute,
                           "weekdays":sorted(weekdays),"timezone":"Asia/Singapore"}
        if phase=="start" and enabled_lines(store,provider,region,phase):
            jobs.append(identifier)
    return {"schema":2,"directory":str(directory),"regions":regions,"jobs":jobs,"schedules":specs}


def line_delivery(line, settings, phone):
    """A switch is a preference. Eligibility also requires a master switch and a working schedule."""
    if not line.push_enabled:
        return "Line alerts off"
    kinds = ("buy", "monitor", "monitor_start")
    selected = [kind for kind in kinds if line.alert_enabled(kind)]
    if not selected:
        return "Choose a signal in Alerts"
    if not any(getattr(settings, "phone_" + kind) for kind in selected):
        return "Enable a signal in Settings"
    return phone


def sync_schedules(store,provider,platform_name,report=None):
    if not hasattr(provider,"cache"):
        return "Scheduled checks apply to saved market-data SMAs."
    config=configuration(store,provider,store.path.parent)
    if platform_name=="android":
        from jnius import autoclass
        bridge=autoclass("org.thewongphoto.smaanalyzer.SmaAlertBridge")
        context=autoclass("org.kivy.android.PythonActivity").mActivity
        status=bridge.configure(context,json.dumps(config))
        failures=[]
        for event in json.loads(bridge.takeEvents(context)):
            provider.cache.operation("notification-scheduler",event["job"],event["status"],event["detail"],now=event["at"]/1000)
            if event["status"] in ("failed","blocked"):
                failures.append(event["detail"])
        error=bridge.takeLastError(context)
        if report:
            if not bridge.notificationsAllowed(context):
                report("Enable in Android Settings")
            elif failures or error:
                report("Check schedule in Settings")
            else:
                report("Alerts ready" if config["jobs"] else "No checks scheduled")
        if error:
            event=json.loads(error)
            provider.cache.operation("notification-scheduler","Android","failed",event["detail"],now=event["at"]/1000)
            return event["detail"]+"\n"+status
        if failures:
            return failures[-1]+"\n"+status
        return status
    if platform_name=="ios":
        from .ios_runtime import sync_ios_schedules
        return sync_ios_schedules(config,provider.cache)
    return "Desktop: interactive retrieval only. Android checks enabled SMAs at the scheduled Singapore times."
