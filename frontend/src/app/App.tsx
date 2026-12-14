import { Navigate, Route, Routes } from 'react-router-dom'
import { DataPage } from '../pages/DataPage'
import { RecordsPage } from '../pages/RecordsPage'
import { AppShell } from './AppShell'
import { CalendarPage } from '../pages/CalendarPage'
import { WorkoutLogPage } from '../pages/WorkoutLogPage'
import { SettingsPage } from '../pages/SettingsPage'
import { TodayPage } from '../pages/TodayPage'

export function App(): React.JSX.Element {
  return <Routes>
    <Route element={<AppShell />}>
      <Route index element={<Navigate to="/today" replace />} />
      <Route path="quick-log" element={<Navigate to="/today" replace />} />
      <Route path="calendar" element={<CalendarPage />} />
      <Route path="data" element={<DataPage />} />
      <Route path="records" element={<RecordsPage />} />
      <Route path="workouts" element={<WorkoutLogPage />} />
      <Route path="reports" element={<Navigate to="/today" replace />} />
      <Route path="plans" element={<Navigate to="/today" replace />} />
      <Route path="today" element={<TodayPage />} />
      <Route path="athlete-state" element={<Navigate to="/workouts" replace />} />
      <Route path="load-readiness" element={<Navigate to="/workouts" replace />} />
      <Route path="review-plan" element={<Navigate to="/today" replace />} />
      <Route path="weekly-review" element={<Navigate to="/today" replace />} />
      <Route path="settings" element={<SettingsPage />} />
      <Route path="*" element={<Navigate to="/today" replace />} />
    </Route>
  </Routes>
}
