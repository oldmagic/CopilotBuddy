using System;
using System.Threading;
using GreenMagic;
using Styx.Helpers;
using Styx.WoWInternals;
using Styx.WoWInternals.WoWObjects;
using Timer = System.Threading.Timer;

namespace Styx.Logic.Pathing
{
    public sealed class SmoothMover : IPlayerMover
    {
        public static readonly SmoothMover Instance = new SmoothMover();

        private const WoWMovement.MovementDirection Turns =
            WoWMovement.MovementDirection.TurnLeft | WoWMovement.MovementDirection.TurnRight;
        private const float TurnTolerance = 0.09f;
        private const float StartForwardAngle = 0.9f;
        private const float KeepForwardAngle = 1.5f;
        private const int TimerInterval = 15;
        private const int CallGrace = 150;
        private const int MaxCallGap = 1000;

        private readonly Timer _timer;
        private WoWMovement.MovementDirection _held;
        private bool _pressing;
        private long _lastCall;
        private long _turnEnd;
        private long _arrival;

        private SmoothMover()
        {
            _timer = new Timer(_ => OnTimer(), null, Timeout.Infinite, Timeout.Infinite);
            WoWMovement.OnMovementFlagsChanged += args =>
            {
                if (!_pressing)
                    _held &= ~args.Direction;
            };
        }

        public void Move(WoWMovement.MovementDirection direction)
        {
            WoWMovement.Move(direction);
        }

        public void MoveTowards(WoWPoint location)
        {
            LocalPlayer me = ObjectManager.Me;
            ExecutorRand executor = ObjectManager.Executor;
            if (me == null || executor == null)
                return;

            lock (executor.AssemblyLock)
            {
                WoWMovementInfo info = me.MovementInfo;
                if (info.IsSwimming || info.IsFlying || me.IsOnTransport || me.InVehicle || me.OnTaxi)
                {
                    Release();
                    WoWMovement.ClickToMove(location);
                    return;
                }

                long now = Environment.TickCount64;
                _lastCall = now;
                if (info.IsFalling)
                    return;

                WoWPoint position = me.Location;
                float distance = position.Distance2D(location);
                float speed = info.CurrentSpeed > 1f ? info.CurrentSpeed : Math.Max(info.RunSpeed, 2.5f);
                float turnSpeed = info.TurnSpeed > 0.5f && info.TurnSpeed < 20f ? info.TurnSpeed : (float)Math.PI;
                float angle = AngleTo(position, me.Rotation, location);
                float size = Math.Abs(angle);
                _arrival = now + (long)(distance / speed * 1000f);

                bool forwardHeld = (_held & WoWMovement.MovementDirection.Forward) != 0;
                bool insideTurn = size > 0.3f && distance < 2f * speed / turnSpeed * Math.Sin(Math.Min(size, Math.PI / 2));
                bool forward = !insideTurn && size < (forwardHeld ? KeepForwardAngle : StartForwardAngle);

                var turn = WoWMovement.MovementDirection.None;
                if (size > TurnTolerance)
                {
                    turn = angle > 0f ? WoWMovement.MovementDirection.TurnLeft : WoWMovement.MovementDirection.TurnRight;
                    _turnEnd = now + (long)(size / turnSpeed * 1000f);
                }

                Hold(turn | (forward ? WoWMovement.MovementDirection.Forward : WoWMovement.MovementDirection.None));
            }
        }

        public void MoveStop()
        {
            Release();
            WoWMovement.MoveStop();
        }

        internal bool IsRunningStraight(int milliseconds)
        {
            return _held == WoWMovement.MovementDirection.Forward && _arrival - Environment.TickCount64 > milliseconds;
        }

        internal void Release()
        {
            ExecutorRand executor = ObjectManager.Executor;
            if (executor == null || _held == WoWMovement.MovementDirection.None)
                return;

            lock (executor.AssemblyLock)
                Hold(WoWMovement.MovementDirection.None);
        }

        private static float AngleTo(WoWPoint from, float rotation, WoWPoint to)
        {
            double angle = Math.Atan2(to.Y - from.Y, to.X - from.X) - rotation;
            return (float)Math.IEEERemainder(angle, 2 * Math.PI);
        }

        private void Hold(WoWMovement.MovementDirection wanted)
        {
            _pressing = true;
            try
            {
                WoWMovement.MovementDirection drop = _held & ~wanted;
                if (drop != WoWMovement.MovementDirection.None)
                    WoWMovement.MoveStop(drop);

                foreach (WoWMovement.MovementDirection key in new[]
                    { WoWMovement.MovementDirection.Forward, WoWMovement.MovementDirection.TurnLeft, WoWMovement.MovementDirection.TurnRight })
                {
                    if ((wanted & key) != 0)
                        WoWMovement.Move(key);
                }
            }
            finally
            {
                _pressing = false;
            }

            _held = wanted;
            int interval = wanted == WoWMovement.MovementDirection.None ? Timeout.Infinite : TimerInterval;
            _timer.Change(interval, interval);
        }

        private void OnTimer()
        {
            ExecutorRand executor = ObjectManager.Executor;
            if (executor == null || !Monitor.TryEnter(executor.AssemblyLock))
                return;

            try
            {
                long now = Environment.TickCount64;
                WoWMovement.MovementDirection keep = _held;
                if (now >= _turnEnd)
                    keep &= ~Turns;

                long gap = now - _lastCall;
                if (gap > MaxCallGap || (gap > CallGrace && now >= _arrival))
                    keep = WoWMovement.MovementDirection.None;

                if (keep != _held)
                    Hold(keep);
            }
            catch (Exception ex)
            {
                Logging.WriteDebug("[SmoothMover] {0}", ex.Message);
            }
            finally
            {
                Monitor.Exit(executor.AssemblyLock);
            }
        }
    }
}
