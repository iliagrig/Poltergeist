## Hub messages

done = Done.
not_understood = I don't understand.
failed = That didn't work.

## Reply kinds

current_time = It's { DATETIME($time, timeStyle: "short") }.
timer_started = Timer set for { DURATION($duration) }.
timer_elapsed = The timer for { DURATION($duration) } is done.
timers_left = { DURATION($left) } left.
no_timers = There are no timers.
timer_cancelled = Timer for { DURATION($duration) } cancelled.
soonest_timer_cancelled = Soonest timer for { DURATION($duration) } cancelled.
no_such_timer = There's no timer for { DURATION($duration) }.
which_timer = There are several timers: say which, by its duration.

## Units for DURATION: $n of the unit

unit_hour = { $n ->
        [one] { $n } hour
       *[other] { $n } hours
    }
unit_minute = { $n ->
        [one] { $n } minute
       *[other] { $n } minutes
    }
unit_second = { $n ->
        [one] { $n } second
       *[other] { $n } seconds
    }
