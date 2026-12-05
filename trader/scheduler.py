"""
Runs main.run_cycle() on a repeating schedule during US market hours.

Only start this after you've run `python -m trader.main` manually several
times and are comfortable with what it does. This is the "fully automatic,
unattended" mode -- there is no human approval step once this is running.

Note: US market hours are roughly 21:30-04:00 WIB (next day) during EDT, or
22:30-05:00 WIB during EST -- Indonesia is far outside the US trading day, so
this is genuinely meant to run unattended overnight your time.
"""
import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from .main import run_cycle
from .dashboard import start_dashboard_if_configured
from .logging_setup import get_logger

log = get_logger(__name__)
logging.getLogger("apscheduler").setLevel(logging.WARNING)


def guarded_run():
    # run_cycle() checks Alpaca's market clock itself.
    run_cycle()


def main():
    start_dashboard_if_configured()
    scheduler = BlockingScheduler(timezone="America/New_York")
    # Every 30 minutes during market hours; APScheduler's cron trigger still
    # fires outside market hours too, so guarded_run() does the actual check.
    #
    # misfire_grace_time: if the process was asleep/frozen/offline right when
    # a slot was due, APScheduler normally just logs "missed" and gives up on
    # that slot entirely -- which is exactly what silently dropped every
    # cycle overnight on Sept 15/16 when the Mac slept for ~4 hours. Setting
    # a grace window means a SHORT interruption (laptop briefly asleep, wifi
    # blip) still runs the moment it wakes up instead of skipping silently.
    # A gap longer than this still just skips -- this isn't a fix for the
    # Mac being off for hours, only for short blips.
    scheduler.add_job(
        guarded_run, "cron",
        day_of_week="mon-fri", hour="9-16", minute="*/30",
        misfire_grace_time=1800,  # 30 min grace
        coalesce=True,             # if multiple slots were missed, just run once when it wakes
    )
    log.info("Scheduler started. Waiting for next market-hours slot...")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("Scheduler stopped.")


if __name__ == "__main__":
    main()
