## Hub messages

done = Готово.
not_understood = Не понимаю.
failed = Не получилось.

## Reply kinds

current_time = Сейчас { DATETIME($time, timeStyle: "short") }.
timer_started = Засекаю { DURATION($duration, case: "accusative") }.
timer_elapsed = Таймер на { DURATION($duration, case: "accusative") } закончился.
timers_left = Ещё { DURATION($left) }.
no_timers = Таймеров нет.
timer_cancelled = Отменил таймер на { DURATION($duration, case: "accusative") }.
soonest_timer_cancelled = Отменил ближайший таймер на { DURATION($duration, case: "accusative") }.
no_such_timer = Таймера на { DURATION($duration, case: "accusative") } нет.
which_timer = Таймеров несколько: скажите, на сколько тот, что отменить.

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
