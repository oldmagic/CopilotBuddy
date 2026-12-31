using System;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;

namespace GreenMagic
{
    /// <summary>
    /// Fast cached Marshal.SizeOf for generic types.
    /// Avoids repeated reflection calls.
    /// </summary>
    public static class FastSize<T>
    {
        public static readonly int Size;
        public static readonly uint SizeU;

        static FastSize()
        {
            Size = Marshal.SizeOf(typeof(T));
            SizeU = (uint)Size;
        }
    }

    internal static class DirectRead<T>
    {
        public static readonly bool IsSupported = !RuntimeHelpers.IsReferenceOrContainsReferences<T>()
            && IsPlain(typeof(T)) && (typeof(T).IsEnum || Marshal.SizeOf(typeof(T)) == Unsafe.SizeOf<T>());

        private static bool IsPlain(Type type)
        {
            if (type.IsEnum)
                return true;
            if (type.IsPrimitive)
                return type != typeof(bool) && type != typeof(char);
            if (!type.IsValueType || type.IsGenericType || type.IsAutoLayout)
                return false;
            foreach (FieldInfo field in type.GetFields(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
            {
                if (!IsPlain(field.FieldType))
                    return false;
            }
            return true;
        }
    }
}
