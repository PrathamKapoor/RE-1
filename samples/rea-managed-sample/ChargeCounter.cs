using System;

public static class ChargeCounter
{
    public static int AfterShot(int charges, bool aiming)
    {
        if (!aiming || charges <= 0) return charges;
        return charges - 1;
    }

    public static void Main()
    {
        Console.WriteLine(AfterShot(8, true));
    }
}
