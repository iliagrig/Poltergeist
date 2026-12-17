## Hub messages

done = Done.
not_understood = I don't understand.
failed = That didn't work.

## Reply kinds

current_time = It's { DATETIME($time, timeStyle: "short") }.
time_in = It's { DATETIME($time, timeStyle: "short") } in { PLACE($zone) }.
weekday_of = { WHEN($date) ->
        [past] { DATE($date) } was a { WEEKDAY($date) }.
        [today] Today is { WEEKDAY($date) }, { DATE($date) }.
       *[future] { DATE($date) } is a { WEEKDAY($date) }.
    }
days_until = { WHEN($date) ->
        [past] { DATE($date) } was { $days } { $days ->
            [one] day
           *[other] days
        } ago.
        [today] That's today.
       *[future] { $days } { $days ->
            [one] day
           *[other] days
        } until { DATE($date) }.
    }
calculated = { EXPRESSION($expression) } is { $approximate ->
        [true] about { $result }
       *[false] { $result }
    }.
cannot_calculate = { $reason ->
        [division_by_zero] You can't divide by zero.
        [too_big] That number is too big.
       *[not_real] There's no real answer.
    }
timer_started = Timer set for { DURATION($duration) }.
timer_elapsed = The timer for { DURATION($duration) } is done.
timers_left = { DURATION($left) } left.
no_timers = There are no timers.
timer_cancelled = Timer for { DURATION($duration) } cancelled.
soonest_timer_cancelled = Soonest timer for { DURATION($duration) } cancelled.
no_such_timer = There's no timer for { DURATION($duration) }.
which_timer = There are several timers: say which, by its duration.

## For EXPRESSION: $a and $b as said

expression_plus = { $a } plus { $b }
expression_minus = { $a } minus { $b }
expression_times = { $a } times { $b }
expression_divided_by = { $a } divided by { $b }
expression_power = { $a } to the power of { $b }
expression_percent_of = { $a }% of { $b }
expression_sqrt = the square root of { $a }
expression_negative = minus { $a }

## For DATE: a date with its year

date_with_year = { $date }, { $year }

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
