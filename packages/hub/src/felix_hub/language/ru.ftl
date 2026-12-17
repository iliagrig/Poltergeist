## Hub messages

done = Готово.
not_understood = Не понимаю.
failed = Не получилось.

## Reply kinds

current_time = Сейчас { DATETIME($time, timeStyle: "short") }.
time_in = { PLACE($zone) }: { DATETIME($time, timeStyle: "short") }.
weekday_of = { WHEN($date) ->
        [past] { DATE($date) } { WEEKDAY($date, as: "number") ->
            [3] была
            [5] была
            [6] была
            [7] было
           *[other] был
        } { WEEKDAY($date) }.
        [today] Сегодня { WEEKDAY($date) }, { DATE($date) }.
       *[future] { DATE($date) } будет { WEEKDAY($date) }.
    }
days_until = { WHEN($date) ->
        [past] С { DATE($date) } { $days ->
            [one] прошёл { $days } день
            [few] прошло { $days } дня
           *[many] прошло { $days } дней
        }.
        [today] Это сегодня.
       *[future] До { DATE($date) } { $days } { $days ->
            [one] день
            [few] дня
           *[many] дней
        }.
    }
timer_started = Засекаю { DURATION($duration, case: "accusative") }.
timer_elapsed = Таймер на { DURATION($duration, case: "accusative") } закончился.
timers_left = Ещё { DURATION($left) }.
no_timers = Таймеров нет.
timer_cancelled = Отменил таймер на { DURATION($duration, case: "accusative") }.
soonest_timer_cancelled = Отменил ближайший таймер на { DURATION($duration, case: "accusative") }.
no_such_timer = Таймера на { DURATION($duration, case: "accusative") } нет.
which_timer = Таймеров несколько: скажите, на сколько тот, что отменить.

## For DATE: a date with its year

date_with_year = { $date } { $year } года

## Units for DURATION: $n of the unit, in $case

unit_hour = { $n ->
        [one] { $n } час
        [few] { $n } часа
       *[many] { $n } часов
    }
unit_minute = { $case ->
        [accusative] { $n ->
            [one] { $n } минуту
            [few] { $n } минуты
           *[many] { $n } минут
        }
       *[nominative] { $n ->
            [one] { $n } минута
            [few] { $n } минуты
           *[many] { $n } минут
        }
    }
unit_second = { $case ->
        [accusative] { $n ->
            [one] { $n } секунду
            [few] { $n } секунды
           *[many] { $n } секунд
        }
       *[nominative] { $n ->
            [one] { $n } секунда
            [few] { $n } секунды
           *[many] { $n } секунд
        }
    }
